"""Hardware-free MIDI doubles used by the test suite and downstream tests."""
class FakeOutput:
    def __init__(self): self.messages = []; self.closed = False
    def send(self, message): self.messages.append(message.copy())
    def close(self): self.closed = True

class FakeInput:
    def __init__(self, messages=()): self.messages = list(messages); self.closed = False
    def iter_pending(self):
        pending, self.messages = self.messages, []
        return iter(pending)
    def close(self): self.closed = True

class FakeBackend:
    def __init__(self, inputs=("Elektron Syntakt MIDI IN",), outputs=("Elektron Syntakt MIDI OUT",), input_messages=()):
        self.inputs, self.outputs = list(inputs), list(outputs)
        self.opened_input, self.opened_output = None, None
        self.opened_input_port, self.opened_output_port = None, None
        self.input_messages = list(input_messages)
        self.input_ports, self.output_ports = [], []
    def input_names(self): return list(self.inputs)
    def output_names(self): return list(self.outputs)
    def open_input(self, name):
        self.opened_input = name
        port = FakeInput(self.input_messages)
        self.input_ports.append(port)
        self.opened_input_port = port
        return port
    def open_output(self, name):
        self.opened_output = name
        port = FakeOutput()
        self.output_ports.append(port)
        self.opened_output_port = port
        return port
