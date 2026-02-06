import socket
import json
import time
from tags import TagManager

class ModbusPoller:
    def __init__(self, ip, port, tag_manager, poll_interval=0.1, service_host='127.0.0.1', service_port=15020):
        self.ip = ip
        self.port = port
        self.tag_manager = tag_manager
        self.poll_interval = poll_interval
        self.service_host = service_host
        self.service_port = service_port
        self._stop = False

    def start(self):
        self._stop = False
        while not self._stop:
            self.poll_once()
            time.sleep(self.poll_interval)

    def stop(self):
        self._stop = True

    def poll_once(self):
        tags_to_poll = []
        for tag in self.tag_manager.tags:
            tags_to_poll.append({
                'tag': tag['address'],
                'type': tag['type'],
                'address': tag['address']
            })
        request = {
            'cmd': 'poll',
            'ip': self.ip,
            'port': self.port,
            'tags': tags_to_poll
        }
        try:
            with socket.create_connection((self.service_host, self.service_port), timeout=2) as sock:
                sock.sendall((json.dumps(request) + '\n').encode('utf-8'))
                response = self._recv_all(sock)
                data = json.loads(response)
                for tag, value in data.get('results', {}).items():
                    self.tag_manager.set_value(tag, value)
        except Exception as e:
            print(f"Error communicating with C++ Modbus service: {e}")
            for tag in self.tag_manager.tags:
                self.tag_manager.set_value(tag['address'], None)

    def _recv_all(self, sock):
        buffer = b''
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buffer += chunk
            if b'\n' in chunk:
                break
        return buffer.decode('utf-8').strip()

# Example usage:
if __name__ == "__main__":
    tm = TagManager()
    poller = ModbusPoller('192.168.x.x', 502, tm, poll_interval=2.0)
    try:
        poller.start()
    except KeyboardInterrupt:
        poller.stop() 