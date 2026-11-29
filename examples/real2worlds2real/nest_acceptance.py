"""Keep a native support receipt while its contact remains active during sleep."""


class NativeSupportLedger:
    def __init__(self):
        self.proven = False
        self.impulse_ns = 0.0
        self.control_step = None

    def observe(self, lost, impulse_ns, control_step):
        if lost:
            self.proven = False
        elif impulse_ns > 0.0001:
            self.proven = True
            self.impulse_ns = float(impulse_ns)
            self.control_step = int(control_step)

    def qualified(self, contact_active):
        return bool(self.proven and contact_active)
