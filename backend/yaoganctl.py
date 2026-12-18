"""Yaogan Lighting Studio v2. One UTF-8 JSON request per invocation."""
import json
import sys

import lighting_worker as worker
from lighting_devices import discover, MODES


def call(api, request):
    from lighting_studio import MODELS
    if type(request) is not dict or request.keys() - {'action','device','values'}:
        raise ValueError('Expected action, device and optional values')
    action, key = request['action'], request.get('device', '')
    values = request.get('values')
    if type(key) is not str or type(action) is not str:
        raise ValueError('Invalid action/device')
    if 'values' in request and (action not in ('start','set') or type(values) is not dict):
        raise ValueError('values must be a settings object for start/set')
    if action == 'set' and not values:
        raise ValueError('No changes supplied')
    if action == 'schema':
        import made90ctl
        import g610ctl
        return dict(actions=['devices','schema','get','set','start','stop','status'],
                    g610=g610ctl.schema(), made90=made90ctl.schema(),
                    generic={'mode':MODES,'color':'#RRGGBB','brightness':[0,100],'speed':[0,100]},
                    via={'mode':['solid'],'color':'#RRGGBB','brightness':[0,100]})
    if action == 'devices':
        result = discover()
        result['native'] = [dict(id=k,name=MODELS[k][0],connected=connected,
                                 running=api.invoke(k,'running',[])) for k,connected in api.devices().items()]
        result['active'] = worker.command('status')
        return result
    if key not in MODELS:
        if key.startswith('via:') and values and 'speed' in values:
            raise ValueError('VIA does not support speed')
        return worker.command(action, key, values)
    if action == 'status':
        frame = api.invoke(key, 'frame', [])
        return dict(connected=api.devices()[key], running=api.invoke(key,'running',[]),
                    state=frame['state'], timestamp_ms=frame['timestamp_ms'])
    if action == 'stop':
        return dict(requested=api.invoke(key,'stop_renderer',[]))
    if action == 'start' and not api.devices()[key]:
        raise ValueError('未连接指定型号')
    if action in ('set','start') and values:
        api.invoke(key,'save',[values])
    if action == 'start':
        return dict(requested=api.invoke(key,'start_renderer',[]))
    if action in ('set','get'):
        return api.invoke(key,'state',[])['values']
    raise ValueError('Unknown action')


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        worker.worker(sys.argv[2])
        return 0
    try:
        if len(sys.argv) == 1 or sys.argv[1] == '-':
            data = sys.stdin.buffer.read(65537)
            if len(data)>65536:
                raise ValueError('Request exceeds 64 KiB')
            req = json.loads(data.decode('utf-8-sig'))
        else:
            if len(sys.argv)>3:
                raise ValueError('Use stdin for JSON')
            req = dict(action=sys.argv[1],device=sys.argv[2] if len(sys.argv)==3 else '')
        from lighting_studio import Studio
        result = call(Studio(),req)
        print(json.dumps(dict(version=2,ok=True,data=result),allow_nan=False))
        return 0
    except Exception as exc:
        print(json.dumps(dict(version=2,ok=False,error=str(exc)[:250])))
        return 1


if __name__ == '__main__':
    sys.exit(main())
