"""Independent virtual environment; deterministic sampling, not real sensors.

A virtual room at UTC+8. Weather persists for six hours; temperature and
light vary continuously before quantization. Brief sounds occur independently
of conversations. No timers, writes or model calls.
"""
from __future__ import annotations

import hashlib
import math

VERSION = "virtual-room-v1"
OFFSET = 8 * 3600


def _draw(owner, channel, interval):
    raw = hashlib.sha256(f"{VERSION}:{owner}:{channel}:{interval}".encode()).digest()
    return int.from_bytes(raw[:8], "big") / 2**64


def _weather(owner, period):
    n = _draw(owner,"weather",period)
    return "晴朗" if n < .5 else "多云" if n < .8 else "下雨"


def sample(owner, now):
    """Same owner and time yield the same sample across workers/restarts."""
    local = now + OFFSET
    hour = (local % 86400) / 3600
    # A single virtual climate; no geolocation or physical perception.
    daylight = max(0.0, math.sin(math.pi * (hour-6)/12)) if 6 <= hour <= 18 else 0
    weather_period = math.floor(local/21600)
    weather = _weather(owner, weather_period)
    previous = _weather(owner,weather_period-1)
    transition = min(1.0, (local%21600)/1800)
    def blend(values):
        return values[previous]*(1-transition)+values[weather]*transition
    cloud = blend({"晴朗":1.0,"多云":.65,"下雨":.35})
    cooling = blend({"晴朗":0,"多云":-.8,"下雨":-2})
    # Peak warmth in mid-afternoon; continuity even at day boundaries.
    temp = 22 + 2.8*math.cos(2*math.pi*(hour-15)/24)+cooling
    light = round(10+80*daylight*cloud)
    period = math.floor(local/600)
    within = local%600
    event = _draw(owner,"sound",period)
    duration = 60 + int(_draw(owner,"duration",period)*120)
    start = int(_draw(owner,"start",period)*(600-duration))
    background = "细密雨声" if weather=="下雨" else "安静"
    sound = background
    if start <= within < start+duration and event < .22:
        if weather=="下雨":
            sound = "雨声夹杂短暂风声"
        elif 6 <= hour < 20:
            sound = "短暂的鸟鸣" if event < .11 else "远处的脚步声"
        else:
            sound = "远处轻微声响"
    daypart = "清晨" if 5<=hour<8 else "白天" if 8<=hour<17 else "傍晚" if 17<=hour<20 else "夜晚"
    return {"revision":0,"updated":now,"engine":VERSION,"blocks":[{
        "name":"独立模拟环境","source":"simulated",
        "properties":{"场景":"室内","时段":daypart,"天气":weather,
                      "温度(℃)":round(temp,1),"光照(0–100)":light,"声音":sound},
        "frequency":{"场景":"stable"},"body":""
    }]}
