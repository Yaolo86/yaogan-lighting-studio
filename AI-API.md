# 耀感灯控 · 本地 JSON 接口 v2

先让 AI 调用 `YaoganCtl.exe devices` 和 `YaoganCtl.exe schema`，然后选择具体目标。每次启动处理一条请求，输出一个 JSON 对象，退出码 0 表示请求成功，1 表示失败。写入参数从标准输入读取 UTF-8 JSON，最大 64 KiB。无需启动 GUI，不监听外部端口。OpenRGB 模式仅连接 127.0.0.1 的 SDK 服务。

## PowerShell 示例

~~~powershell
.\YaoganCtl.exe devices
.\YaoganCtl.exe schema
.\YaoganCtl.exe status g610
.\YaoganCtl.exe get made90
'{"action":"set","device":"g610","values":{"brightness":45,"idle_brightness":5}}' | .\YaoganCtl.exe -
'{"action":"start","device":"made90","values":{"brightness":65,"mouse_clicks":true}}' | .\YaoganCtl.exe -
.\YaoganCtl.exe stop made90
~~~

## 通用设备与 AI 自动化

~~~python
import json, subprocess, time

def call(action, device="", **values):
    request = {"action": action, "device": device}
    if values:
        request["values"] = values
    result = subprocess.run(["./YaoganCtl.exe", "-"],
        input=json.dumps(request).encode(), capture_output=True, timeout=35)
    obj = json.loads(result.stdout)
    if result.returncode or not obj["ok"]:
        raise RuntimeError(obj.get("error"))
    return obj["data"]

devices = call("devices")["devices"]
for row in devices:
    print(row["id"], row["name"], row["available"], row["modes"])

# 替换为用户选择的设备 ID。不要自动挑第一把。
def light(device):
    row = next(d for d in devices if d["id"] == device and d["available"])
    call("start", row["id"], mode="solid", brightness=50, color="#337AFF")
    for _ in range(8):
        state = call("status", device)["status"]
        if state["state"] == "live":
            return state["applied"]
        if state["state"] == "error":
            raise RuntimeError(state["error"])
        time.sleep(0.5)
    raise TimeoutError("请重新查询设备状态")

# call("stop", device)
~~~

| action | 行为 |
|---|---|
| devices | native 列出内置型号及连接状态，devices 列出通用通道及候选，errors 按通道记录检测异常，active 表示当前通用后台 |
| schema | 返回内置参数的 JSON Schema 与通用模式、范围 |
| get | 原生返回设置对象，通用返回 values 和 status |
| set | 局部保存 values，若对应后台已运行则自动应用，不主动启动 |
| start | 应用可选 values 并请求运行。通用设备同一时间只能启用一把 |
| status | 原生返回 running、state、timestamp_ms、connected。通用返回 values 和 status；省略 device 则只查询当前通用后台 |
| stop | 请求结束指定后台，重复调用不会启动其他设备 |

通用设备 ID 由通道和设备标识的哈希组成。更换 USB 接口、重装驱动后应重新枚举。不要把接收器在线、available 或 start 返回成功当作实物亮灯确认。原生设备看 state 是否为 live。通用设备看 status.state（starting、live、stopping、idle、error），并核对 applied。live 表示驱动调用成功，不能证明硬件实际发光。停止后等待 idle 再切换设备。

- windows / openrgb 支持 solid、breath、wave、music、reactive，color 为 #RRGGBB，brightness 和 speed 为 0–100 整数。音乐模式的 speed 表示灵敏度。通用键鼠触发来自本机全部键盘及左右键，只产生整板亮度变化。
- via 只支持 solid、color、brightness。扫描只列出符合接口特征的候选，必须确认设备支持标准 VIA 12/13 RGB Matrix 或 RGBLight 才能请求启动。不会写 EEPROM、键位或固件。
- 原生 G610 和 MADE90 的配置按型号共享。更改前可先 get 留存旧值，需要时用 set 恢复。AI 应只向用户指定的设备发出写入请求。
