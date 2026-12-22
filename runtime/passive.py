"""Local, non-blocking checks. The scanner sees typed metadata only.

Adapted from is-gpt-nerfed (ff0d7c0c) and codex-monitor (8c74ca63).
See licenses/ for the original MIT notices. No provider calls or model ranking.
"""
from collections import Counter
import json
import re

import evidence as ev
import trace_codec


def normalize_usage(u):
    """Port of codex-monitor/lib/session-parser.js normalizeUsage (lines 41–51).
    Preserve unobserved values as None. A missing count is not a measured zero.
    """
    def meter(field, details=None, alternative=None):
        val = u.get(field)
        if val is None and isinstance(u.get(details), dict):
            val = u[details].get(alternative)
        return val if type(val) is int and 0 <= val < 2**53 else None
    return dict(inp=meter('input_tokens'), out=meter('output_tokens'),
                cached=meter('cached_input_tokens', 'input_tokens_details', 'cached_tokens'),
                reason=meter('reasoning_output_tokens', 'output_tokens_details', 'reasoning_tokens'))


def put_event(events, rid, row):
    """Deduplicate by response, rejecting contradictory copies instead of summing them."""
    old = events.get(rid)
    if old is None:
        events[rid] = row
        return
    if old.get('conflict'):
        return
    fields = ('client', 'reason', 'inp', 'out', 'cached')
    for k in fields:
        if old.get(k) not in (None, '') and row.get(k) not in (None, '') and old[k] != row[k]:
            old.update(conflict=True, client='', reason=None, inp=None, out=None, cached=None)
            return
    for k in fields:
        if old.get(k) in (None, ''):
            old[k] = row.get(k)


def hidden_models(home):
    """is-gpt-nerfed hidden_models, restricted to the local model cache."""
    try:
        data = json.loads((home / 'models_cache.json').read_bytes()).get('models', [])
        entries = data.values() if isinstance(data, dict) else data
        return frozenset(v['slug'].lower() for v in entries if isinstance(v, dict)
                         and ev.model(v.get('slug')) and str(v.get('visibility')).lower() == 'hide')
    except (OSError, AttributeError, ValueError, TypeError):
        return frozenset()


def applied_snapshot(p):
    settings = p.get('thread_settings')
    if not isinstance(settings, dict):
        return {}
    return {'model': ev.model(settings.get('model')),
            'effort': ev.model(settings.get('reasoning_effort')),
            'tier': ev.model(settings.get('service_tier'))}


def before_turn(path, previous_end, start, thread):
    """Look ONLY between two adjacent, indexed turns in the same file.
    Codex often persists thread_settings_applied after the previous end offset.
    """
    if not isinstance(previous_end, int) or not 0 <= previous_end <= start:
        return None
    if start - previous_end > 256 * 1024:
        return None
    if start == previous_end:
        return {}
    try:
        with path.open('rb') as f:
            f.seek(previous_end)
            data = f.read(start - previous_end)
        if len(data) != start - previous_end or not data.endswith(b'\n'):
            return None
        applied = {}
        for line in data.split(b'\n'):
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get('type') != 'event_msg':
                continue
            p = rec.get('payload')
            if not isinstance(p, dict):
                return None
            if p.get('type') == 'task_started':
                return None
            if p.get('type') == 'thread_settings_applied' and p.get('thread_id') == thread:
                applied = applied_snapshot(p)
        return applied
    except (OSError, TypeError, ValueError, AttributeError, RecursionError):
        return None


def scan_turn(current, previous, applied, hidden):
    """is-gpt-nerfed scan_rollout adapted to a verified pair of local turns.

    Retain the applied/undocumented distinction and context check. An absent
    settings event can be a log gap. It cannot establish a backend downgrade.
    """
    found = []
    if not current or not current.context:
        return found
    if current.context.lower() in hidden:
        found.append(dict(kind='hidden_model', after=current.context))
    if len(current.contexts) > 1 or len(current.efforts) > 1:
        found.append(dict(kind='mixed_settings'))
    if not previous or not previous.context:
        return found
    for field, old, new in (('model', previous.context, current.context),
                            ('effort', previous.effort, current.effort)):
        if old and new and old != new:
            if applied is None:
                category = 'unverified'
            elif applied.get(field) == new:
                category = 'applied'
            else:
                category = 'undocumented'
            found.append(dict(kind=category + '_' + field + '_change', before=old, after=new))
    if (previous.context == current.context and previous.effort == current.effort
            and current.effort and previous.window and current.window
            and previous.window != current.window):
        found.append(dict(kind='context_window_change', before=previous.window, after=current.window))
    return found


def branch_differences(current, parent):
    if not (parent and current and current.context and parent.context):
        return []
    changes = []
    if parent.context != current.context:
        changes.append(dict(kind='branch_model', before=parent.context, after=current.context))
    if parent.effort and current.effort and parent.effort != current.effort:
        changes.append(dict(kind='branch_effort', before=parent.effort, after=current.effort))
    return changes


# These fields occur on handle_responses spans. They are client-resolved
# settings, possibly several times per request. Never pair them by timestamp.
_FIELD = re.compile(r'(?<![\w.])((?:thread|turn)[._]id|codex\.(?:turn|request)\.reasoning_effort)'
                    r'="?([a-zA-Z0-9_./:+@-]{1,128})(?=["\s,}\]]|$)')


def step_effort(line, thread, turn):
    values = {}
    for key, value in _FIELD.findall(line):
        values.setdefault(key.replace('_id', '.id'), set()).add(value)
    if values.get('thread.id') != {thread} or values.get('turn.id') != {turn}:
        return
    request = values.get('codex.request.reasoning_effort', set())
    choice = values.get('codex.turn.reasoning_effort', set())
    if len(request) != 1 or len(choice) > 1:
        return
    effort = next(iter(request))
    if effort in ev.EFFORT_NAMES + ('default',):
        return effort, next(iter(choice), '')


def observe_record(store, line, target, at, key, thread, turn):
    """Secondary source when the client already wrote an inbound trace to SQLite.
    Keep only the same restricted facts as the desktop pipe, never the message.
    """
    if not key or not isinstance(line, str) or len(line) > 2_000_000:
        return
    decoded = trace_codec.decode(line, target)
    if not decoded:
        return
    from desktop import desktop_observe as obs
    source, obj = decoded
    phase = obj.get('type')
    body = obj.get('response')
    if phase not in obs.phases or not isinstance(body, dict):
        return
    rid = body.get('id')
    tag = ev.ref(key, 'response', rid)
    if not tag or obj.get('response_id', rid) != rid:
        return
    for part in (body, obj):
        if part.get('thread_id', thread) != thread or part.get('turn_id', turn) != turn:
            return
    if tag not in store and len(store) >= 2048:
        return
    group = store.setdefault(tag, [])
    if len(group) > 16:
        return
    facts = json.dumps(obs.evidence(obj, key), separators=(',', ':'))
    item = dict(phase=phase, facts=facts, moment=at, source=source)
    if not any(x['facts'] == facts and x['phase'] == phase for x in group):
        group.append(item)


def assess(rows, roll, changes, logs, signals, expected, attempts, background, stale):
    """One result per turn. All claims of a lower model require a scoped receipt."""
    if background:
        return dict(level='unknown', label='后台任务单列', state='excluded')
    if stale or not roll or not roll.context or logs.get('partial'):
        return dict(level='unknown', label='等待读取', state='partial')
    # A conflicting completion still occupies a row in the coverage denominator.
    # Otherwise one good response plus a contradiction would look like 100% coverage.
    eligible = [(i, x) for i, x in enumerate(rows, 1) if not any(
        x.get(k) for k in ('warmup', 'background', 'compaction', 'unclearPurpose', 'incomplete'))]
    scoped = [(i, x) for i, x in eligible if not x.get('conflict')]
    steps = Counter()
    for (request, configured), count in logs['steps'].items():
        if not configured or configured == roll.effort:
            steps[request] += count
    difference = (len(roll.efforts) == 1 and any(
        x != 'default' and x != roll.effort for x in steps))
    counts = Counter(x['client'] for _, x in scoped if x.get('client'))
    sent = {ev.model(a['client']) for a in attempts if a['kind'] == 'sampling'
            and a['began'] and not a['conflict']}
    sent.discard('')
    changed = sorted(x for x in set(counts) | sent if x.lower() != roll.context.lower())
    by_kind = {}
    for i, row in scoped:
        by_kind.setdefault(row['decision']['kind'], []).append(i)
    lower = by_kind.get('downgrade', [])
    lower_preselected = [i for i in lower if expected and rows[i-1].get('client')
                         and rows[i-1]['client'].lower() != expected.lower()]
    targets = sorted({rows[i-1]['report'] for i in lower})
    link = sum(bool(x.get('report')) for _, x in scoped)
    routes = [dict(request=a, target=b, source=k) for a,b,k in sorted(signals) if a and b and a.lower()!=b.lower()]
    kinds = {x['kind'] for x in changes}
    level, label, state = 'unknown', '降智未知', 'unknown'
    if lower:
        level, state = 'down', 'lower'
        label = '降智到 ' + targets[0] if len(targets) == 1 else '多次低档回报'
    elif any(x.get('conflict') for x in rows):
        level, label, state = 'warn', '证据冲突', 'conflict'
    elif routes or 'route' in by_kind:
        level, label, state = 'warn', '本轮有改派记录', 'reroute'
    elif 'different' in by_kind:
        level, label, state = 'warn', '回报型号不同', 'different'
    elif 'effort' in by_kind or any(r.get('effortDelta') == 'lower' for _,r in scoped):
        level, label, state = 'warn', '回报推理档较低', 'effort'
    elif 'change' in by_kind or 'engine' in by_kind or 'configuration' in by_kind:
        level, label, state = 'warn', '回报标识有变', 'change'
    elif changed:
        level, label, state = 'warn', '客户端请求有变', 'client'
    elif 'branch_model' in kinds or 'branch_effort' in kinds:
        level, label, state = 'warn', '分支设置不同', 'branch'
    elif difference:
        level, label, state = 'warn', '请求档位不同', 'step'
    elif kinds & {'mixed_settings','undocumented_model_change','undocumented_effort_change','hidden_model'}:
        level, label, state = 'warn', '本地设置需核对', 'settings'
    elif link and link == len(scoped) and expected and set(by_kind) == {'same'}:
        label, state = '同名 · 降智未知', 'same'
    return dict(level=level, state=state, label=label, changes=changes, routes=routes,
                attemptModels=sorted(sent), usageModels=sorted(counts), clientChanges=changed,
                steps=dict(steps), stepMismatch=bool(difference), total=len(eligible),
                linked=link, lower=lower, alreadyChanged=lower_preselected,
                conflicts=[i for i,x in eligible if x.get('conflict')],
                reportedLowerEffort=[i for i,x in scoped if x.get('effortDelta')=='lower'],
                different=[i for i,x in scoped if x.get('different')],
                traceMatches=sum(bool(x.get('traceSource') and x.get('report')) for _,x in scoped),
                unreadable=logs.get('malformed',0))
