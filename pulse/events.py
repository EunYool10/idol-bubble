"""실시간 알림 통로 (Server-Sent Events).

연결마다 큐를 하나 두고, 관심 있는 채널(user:<id>, room:<아티스트>, feed:<아티스트>)에 오는 이벤트를 받는다.
이벤트에는 무엇이 바뀌었는지만 담고, 화면은 그걸 보고 바뀐 부분만 다시 가져온다.
"""
import json
import queue
import threading


class Bus:
    def __init__(self):
        self.lock = threading.Lock()
        self.subs = {}          # 채널 -> set(큐)

    def subscribe(self, channels):
        q = queue.Queue(maxsize=200)
        with self.lock:
            for ch in channels:
                self.subs.setdefault(ch, set()).add(q)
        return q

    def unsubscribe(self, q, channels):
        with self.lock:
            for ch in channels:
                s = self.subs.get(ch)
                if s:
                    s.discard(q)
                    if not s:
                        del self.subs[ch]

    def publish(self, channels, event):
        data = json.dumps(event, ensure_ascii=False)
        with self.lock:
            targets = set()
            for ch in channels:
                targets |= self.subs.get(ch, set())
        for q in targets:
            try:
                q.put_nowait(data)
            except queue.Full:      # 못 따라오는 연결은 다시 접속할 때 전체를 다시 받는다
                pass

    def count(self):
        with self.lock:
            return len({id(q) for s in self.subs.values() for q in s})


bus = Bus()
_pending = []
_plock = threading.Lock()


def emit(channels, event):
    """DB에 저장(commit)한 뒤에 보내도록 모아 둔다. 요청 처리가 끝나면 flush()"""
    with _plock:
        _pending.append((tuple(channels), event))


def flush():
    with _plock:
        items = list(_pending)
        _pending.clear()
    for channels, event in items:
        bus.publish(channels, event)


def discard():
    with _plock:
        _pending.clear()
