"""Local, one-client handoff for an explicitly linked ArtDesk tab."""
import argparse
import json
import secrets
import sys
import threading
import time
from urllib import request, error


LEASE_SECONDS = 90
CHAT_TURN_SECONDS = 260


class Link:
    def __init__(self):
        self.lock = threading.Lock()
        self.owner = ""
        self.chat = False
        self.expires = 0
        self.active = 0
        self.state = self.waiting = self.delivery = self.feedback = None

    def handle(self, data):
        with self.lock:
            return self._handle(data, time.monotonic())

    def _handle(self, data, now):
        operation = data.get("op")
        if operation == "open":
            if now < self.active:
                raise ValueError("另一个工作台正在连接 Harness，请先断开。")
            self.owner = secrets.token_hex(16)
            self.chat = data.get("client") == "dsh"
            self.expires = now + 1800
            self.active = now + LEASE_SECONDS
            self.waiting = self.feedback = self.delivery = self.state = None
            return {"owner": self.owner}
        if not self.owner or now > min(self.active, self.expires):
            self.owner = ""
            self.waiting = self.feedback = self.delivery = self.state = None
            raise ValueError("请先在工作台的 AI 助手中连接 Harness。")
        if operation == "check":
            if not self.chat or data.get("owner") != self.owner:
                raise ValueError("本页未连接可对话的 Harness 客户端")
            self.active = max(self.active, now + CHAT_TURN_SECONDS)
            return {"connected":True}
        if operation in ("poll", "close", "ack"):
            if data.get("owner") != self.owner:
                raise ValueError("当前页面未配对")
            if operation == "close":
                self.active = 0
                self.owner = ""
                self.waiting = self.feedback = self.delivery = self.state = None
                return {"closed": True}
            self.active = max(self.active, now + LEASE_SECONDS)
            if operation == "ack":
                if not self.delivery or data.get("id") != self.delivery[0]:
                    raise ValueError("指令已失效")
                self.feedback = {"id": data["id"], "status": str(data.get("status", ""))[:300]}
                self.delivery = None
            if "state" in data:
                self.state = data["state"]
            pending = self.waiting
            if pending:
                self.waiting = None
                self.delivery = (pending["id"], now)
            return {"item": pending}
        if operation == "state":
            return {"state":self.state, "last":self.feedback,
                    "pending": bool(self.waiting or self.delivery)}
        if operation == "send":
            if self.waiting or self.delivery:
                raise ValueError("上一条指令还在处理，请先查询 state。")
            plan=data.get("plan")
            if not isinstance(plan, dict) or plan.get("v") != 1:
                raise ValueError("请传入 v 为 1 的 JSON 对象")
            if len(json.dumps(plan, ensure_ascii=False)) > 50000:
                raise ValueError("指令过长")
            self.waiting={"id":secrets.token_hex(6), "plan":plan}
            return {"queued": self.waiting["id"]}
        raise ValueError("未知连接操作")


def main():
    parser=argparse.ArgumentParser(description="画笺 · 本机 Harness 桥接")
    parser.add_argument("op",choices=("state","send"))
    parser.add_argument("--port",default=8765,type=int)
    args=parser.parse_args()
    if not 1<=args.port<=65535:
        parser.error("端口无效")
    url=f"http://127.0.0.1:{args.port}/api/"
    client=request.build_opener(request.ProxyHandler({}))
    data={"op":args.op}
    try:
        if args.op=="send":
            data["plan"]=json.loads(sys.stdin.read(65000))
        with client.open(url+"options",timeout=8) as response:
            nonce=json.load(response)["nonce"]
        payload=request.Request(url+"link",json.dumps(data).encode(),
                                {"Content-Type":"application/json","X-ArtDesk":nonce})
        with client.open(payload,timeout=8) as response:
            print(json.dumps(json.load(response),ensure_ascii=False))
    except error.HTTPError as exc:
        sys.exit(json.load(exc).get("error","工作台未就绪"))
    except (OSError, ValueError, KeyError):
        sys.exit("请确认工作台端口、连接状态及标准输入 JSON。")


if __name__=="__main__":
    main()
