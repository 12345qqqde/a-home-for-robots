# -*- coding: utf-8 -*-
"""IoT 物模型基类 —— 移植自 LuwuDynamics/xgoduck_runtime_arduino
python/vendor/luwu_os/apps/voice_chat/iot/thing.py（小智 iot 协议格式）。

三层结构里最底层：一个 Thing 描述一个可被语音/LLM 控制的设备，
方法是命令，属性是可读状态。上层的 MCP 服务把这里注册的方法
自动导出成 tools。
"""


class ValueType:
    BOOLEAN = "boolean"
    NUMBER = "number"
    STRING = "string"


class Parameter:
    """方法参数描述（中文说明就是给 LLM 看的说明书）"""

    def __init__(self, name, description, value_type, required=True):
        self.name = name
        self.description = description
        self.value_type = value_type
        self.required = required
        self._value = None

    def set_value(self, value):
        self._value = value

    def get_value(self):
        return self._value

    def to_dict(self):
        return {
            "name": self.name,
            "description": self.description,
            "type": self.value_type,
            "required": self.required,
        }


class Property:
    """状态属性：读取时实时调用 getter"""

    def __init__(self, name, description, getter):
        self.name = name
        self.description = description
        self.getter = getter

    def get_value(self):
        try:
            return self.getter()
        except Exception as e:  # 状态读取失败不影响整体
            return "error: %s" % e

    def to_dict(self):
        return {"name": self.name, "description": self.description}


class Thing:
    """一个可被控制的设备"""

    def __init__(self, name, description):
        self.name = name
        self.description = description
        self.properties = {}
        self.methods = {}

    def add_property(self, name, description, getter):
        self.properties[name] = Property(name, description, getter)

    def add_method(self, name, description, parameters=None, handler=None):
        self.methods[name] = {
            "description": description,
            "parameters": parameters or [],
            "handler": handler,
        }

    def get_descriptor(self):
        return {
            "name": self.name,
            "description": self.description,
            "properties": {k: v.to_dict() for k, v in self.properties.items()},
            "methods": {
                k: {
                    "description": v["description"],
                    "parameters": [p.to_dict() for p in v["parameters"]],
                }
                for k, v in self.methods.items()
            },
        }

    def invoke(self, method, arguments):
        entry = self.methods.get(method)
        if entry is None:
            return {"status": "error", "message": "%s 没有方法 %s" % (self.name, method)}
        for p in entry["parameters"]:
            if p.name in arguments:
                p.set_value(arguments[p.name])
            elif p.required:
                return {"status": "error", "message": "缺少参数: %s" % p.name}
        try:
            result = entry["handler"](entry["parameters"])
        except Exception as e:
            return {"status": "error", "message": str(e)}
        return result if result is not None else {"status": "success"}


class ThingManager:
    """全局设备注册表：MCP tools/list 从这里遍历"""

    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        self.things = {}

    def add_thing(self, thing):
        self.things[thing.name] = thing
        return thing

    def get_thing(self, name):
        return self.things.get(name)

    def invoke(self, command):
        """command = {"name": "Duck", "method": "Sit", "properties": {}}"""
        thing = self.things.get(command.get("name"))
        if thing is None:
            # 只有一个设备时容忍名字不匹配（对齐官方行为）
            if len(self.things) == 1:
                thing = next(iter(self.things.values()))
            else:
                return {"status": "error", "message": "未知设备: %s" % command.get("name")}
        return thing.invoke(command.get("method"), command.get("properties") or {})