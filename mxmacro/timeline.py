"""Editable recording rows, compiled back to the native event timeline."""
from .engine import (
    BTN_NAMES, EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_MOVE,
    EV_MOUSE_UP, EV_MOUSE_WHEEL, EV_SLEEP, FLAG_ABSOLUTE, FLAG_RANDOM_DELAY, MxEvent,
)
from .keys import vk_name
from .programs import compile_flow_steps

_TYPES = {EV_MOUSE_DOWN: 'mouse_down', EV_MOUSE_UP: 'mouse_up',
          EV_KEY_DOWN: 'key_down', EV_KEY_UP: 'key_up',
          EV_MOUSE_MOVE: 'move', EV_MOUSE_WHEEL: 'wheel', EV_SLEEP: 'delay'}


def timeline_rows(events):
    rows = []
    previous = 0
    for event in events:
        action = _TYPES.get(event.type, 'raw')
        if action == 'move' and event.flags & FLAG_ABSOLUTE:
            action = 'absolute_move'
        if event.type in (EV_MOUSE_DOWN, EV_MOUSE_UP):
            target = BTN_NAMES.get(event.a, str(event.a))
        elif event.type in (EV_KEY_DOWN, EV_KEY_UP):
            target = vk_name(event.a)
        elif event.type == EV_MOUSE_MOVE:
            target = f'{event.a},{event.b}'
        elif event.type == EV_MOUSE_WHEEL:
            target = str(event.a)
        else:
            target = '' if action == 'delay' else f'原始事件 {event.type}: {event.a}, {event.b}'
        if action == 'delay':
            minimum = event.a
            maximum = event.b if event.flags & FLAG_RANDOM_DELAY else event.a
        else:
            minimum = maximum = event.t_us - previous
        row = dict(action=action, target=target, min_us=minimum, max_us=maximum,
                   original=event.to_dict(), previous_us=previous)
        row['original_values'] = (action, target, minimum, maximum)
        rows.append(row)
        if event.type != EV_SLEEP:
            previous = event.t_us
    return rows


def compile_timeline(rows):
    """Preserve unchanged event fields; only edited waits/actions are regenerated.

    Absolute event timestamps describe the gaps between non-sleep events. An
    explicit sleep waits in addition to those gaps in the native player.
    """
    events = []
    timestamp = 0
    for number, row in enumerate(rows, 1):
        action, target = row['action'], row['target'].strip()
        minimum, maximum = row['min_us'], row['max_us']
        original = row.get('original')
        unchanged = (action, target, minimum, maximum) == row.get('original_values')
        if minimum < 0 or maximum < minimum:
            if not unchanged:  # Preserve unusual old files until explicitly edited.
                raise ValueError(f'第 {number} 步：延迟范围不正确')
        if maximum > 600_000_000 and not unchanged:
            raise ValueError(f'第 {number} 步：延迟不能超过 600000 毫秒')
        if action == 'delay':
            if minimum != maximum and (minimum % 1000 or maximum % 1000) and not unchanged:
                raise ValueError(f'第 {number} 步：随机延迟须为整数毫秒')
            if unchanged:
                event = MxEvent.from_dict(original)
                event.t_us += timestamp - row['previous_us']
            else:
                event = MxEvent.from_dict({'type': EV_SLEEP, 'a': minimum, 'b': maximum if maximum != minimum else 0,
                                           'flags': FLAG_RANDOM_DELAY if maximum != minimum else 0,
                                           't_us': timestamp})
            events.append(event)
            continue
        if minimum != maximum:
            # Random sleep is additive, so remove the original timestamp gap.
            if minimum % 1000 or maximum % 1000:
                raise ValueError(f'第 {number} 步：随机延迟须为整数毫秒')
            events.append(MxEvent.from_dict({'type': EV_SLEEP, 'a': minimum, 'b': maximum,
                                             'flags': FLAG_RANDOM_DELAY, 't_us': timestamp}))
        else:
            timestamp += minimum
        if original and (action, target) == tuple(row['original_values'][:2]):
            generated = [MxEvent.from_dict(original)]
        else:
            if action == 'raw':
                raise ValueError(f'第 {number} 步：请选择可编辑的操作')
            compile_action = 'move' if action == 'absolute_move' else action
            try:
                generated = compile_flow_steps([{'action': compile_action, 'target': target}])
            except (ValueError, OverflowError) as exc:
                message = str(exc).replace('第 1 步：', '')
                raise ValueError(f'第 {number} 步：{message}') from exc
            if action == 'absolute_move':
                generated[0].flags |= FLAG_ABSOLUTE
        for event in generated:
            event.t_us = timestamp
            events.append(event)
    return events
