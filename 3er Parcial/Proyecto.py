from machine import Pin, PWM, ADC, disable_irq, enable_irq
import sys
import select
import time
import micropython


class Config:
    M_RPWM, M_LPWM, M_REN, M_LEN = 25, 26, 27, 14
    Q_A, Q_B, I_PIN, Z_PIN = 32, 33, 34, 18
    FREQ_HZ = 20000
    DT_MS = 40
    HOME_EN, HOME_DIR, HOME_PWM, HOME_LVL = True, -1, 55, 0
    ACS_SENS, ACS_N, ACS_K, ACS_SIGN = 0.185, 120, 0.35, 1
    M_SIGN, KT_VAL, T_LIM = 1, 0.2317, 0.50
    KP_G, KI_G = 18.0, 45.0
    ENC_PPR, ENC_DEB, ENC_SIGN = 374, 30, 1


class MotorRig:
    def __init__(self, cfg):
        self.cfg = cfg
        Pin(cfg.M_REN, Pin.OUT).on()
        Pin(cfg.M_LEN, Pin.OUT).on()
        self.pwm_pos = PWM(Pin(cfg.M_RPWM), freq=cfg.FREQ_HZ, duty_u16=0)
        self.pwm_neg = PWM(Pin(cfg.M_LPWM), freq=cfg.FREQ_HZ, duty_u16=0)
        self.opt = Pin(cfg.Z_PIN, Pin.IN)
        self.qa = Pin(cfg.Q_A, Pin.IN, Pin.PULL_UP)
        self.qb = Pin(cfg.Q_B, Pin.IN, Pin.PULL_UP)
        self.adc = ADC(Pin(cfg.I_PIN))
        self.adc.atten(ADC.ATTN_11DB)

        self._pos = 0
        self._last_t = 0
        self._origin = 0
        self._i_est = 0.0
        self._v_ref = 0.0
        self._ratio = 1.0
        self._i_acc = 0.0

        self.qa.irq(trigger=Pin.IRQ_RISING, handler=self._on_edge)

    @micropython.native
    def _on_edge(self, _):
        t = time.ticks_us()
        if time.ticks_diff(t, self._last_t) >= self.cfg.ENC_DEB:
            self._last_t = t
            self._pos += -self.cfg.ENC_SIGN if self.qb.value() else self.cfg.ENC_SIGN

    def snapshot_pos(self):
        irq = disable_irq()
        val = self._pos
        enable_irq(irq)
        return val

    def drive(self, cmd):
        val = max(-100.0, min(100.0, cmd * self.cfg.M_SIGN))
        duty = int((abs(val) * 65535) * 0.01)
        if val >= 0:
            self.pwm_neg.duty_u16(0)
            self.pwm_pos.duty_u16(duty)
        else:
            self.pwm_pos.duty_u16(0)
            self.pwm_neg.duty_u16(duty)

    def sample_volts(self):
        s = sum(self.adc.read() for _ in range(self.cfg.ACS_N))
        return (s / self.cfg.ACS_N) * (3.3 / 4095.0)

    def calibrate_sensor(self):
        self.drive(0)
        time.sleep_ms(500)
        self._v_ref = self.sample_volts()
        self._ratio = (0.4 * self._v_ref) if self._v_ref > 0.5 else 0.66
        return self._v_ref

    def current_amps(self):
        dv = self.sample_volts() - self._v_ref
        inst = self.cfg.ACS_SIGN * dv / (self.cfg.ACS_SENS * self._ratio)
        self._i_est += self.cfg.ACS_K * (inst - self._i_est)
        return self._i_est

    def _ir_stable(self):
        for _ in range(3):
            if self.opt.value() != self.cfg.HOME_LVL:
                return False
            time.sleep_ms(1)
        return True

    def find_origin(self, timeout_s=6):
        limit = timeout_s * 1000
        start = time.ticks_ms()
        self.drive(self.cfg.HOME_DIR * self.cfg.HOME_PWM)
        for state, wait_ms in ((True, 2), (False, 1)):
            while self._ir_stable() is state:
                if time.ticks_diff(time.ticks_ms(), start) > limit:
                    self.drive(0)
                    return False
                time.sleep_ms(wait_ms)
        self.drive(0)
        time.sleep_ms(300)
        self._origin = self.snapshot_pos()
        return True

    def pi_update(self, err, dt_s):
        self._i_acc = max(-100.0, min(100.0, self._i_acc + self.cfg.KI_G * err * dt_s))
        return max(-100.0, min(100.0, self.cfg.KP_G * err + self._i_acc))

    def shutdown(self):
        self.drive(0)
        self.pwm_pos.deinit()
        self.pwm_neg.deinit()


class ConsoleRunner:
    def __init__(self, rig):
        self.rig = rig
        self.poller = select.poll()
        self.poller.register(sys.stdin, select.POLLIN)

    def _read_cmd(self):
        if not self.poller.poll(0):
            return False, None
        txt = sys.stdin.readline().strip().lower()
        if txt in ("q", "salir"):
            return True, None
        try:
            return False, float(txt.replace(",", "."))
        except ValueError:
            return False, None

    def _tick_loop(self, handler):
        t_prev = time.ticks_ms()
        while True:
            quit_flag, num = self._read_cmd()
            if quit_flag:
                break
            now = time.ticks_ms()
            dt = max(time.ticks_diff(now, t_prev), 1) * 0.001
            t_prev = now
            handler(num, dt)
            rem = self.rig.cfg.DT_MS - time.ticks_diff(time.ticks_ms(), now)
            if rem > 0:
                time.sleep_ms(rem)

    def run_open_loop(self):
        print("No.1")
        print("Escribe un PWM (-100 a 100)")
        print("Corriente_A,Torque_Estimado_Nm")
        state = {"pwm": 0.0}

        def step(num, _):
            if num is not None:
                state["pwm"] = max(-100.0, min(100.0, num))
            self.rig.drive(state["pwm"])
            amp = self.rig.current_amps()
            print(f"{amp:.3f},{amp * self.rig.cfg.KT_VAL:.4f}")

        self._tick_loop(step)

    def run_closed_loop(self):
        print(f"Control Torque (-{self.rig.cfg.T_LIM} a {self.rig.cfg.T_LIM})")
        print("Torque_Objetivo_Nm,Torque_Estimado_Nm")
        state = {"sp": 0.0}

        def step(num, dt):
            if num is not None:
                state["sp"] = max(-self.rig.cfg.T_LIM, min(self.rig.cfg.T_LIM, num))
            amp = self.rig.current_amps()
            tq = amp * self.rig.cfg.KT_VAL
            if abs(state["sp"]) < 1e-4:
                self.rig._i_acc = 0.0
                self.rig.drive(0.0)
            else:
                out = self.rig.pi_update((state["sp"] / self.rig.cfg.KT_VAL) - amp, dt)
                self.rig.drive(out)
            print(f"{state['sp']:.4f},{tq:.4f}")

        self._tick_loop(step)


def bootstrap():
    rig = MotorRig(Config)
    try:
        v0 = rig.calibrate_sensor()
        print(f"Offset ACS712 calibrado (3.3V): {v0:.3f} V")
        if rig.cfg.HOME_EN:
            print("Buscando posición de inicio con sensor...")
            if not rig.find_origin():
                print("Error: No se detectó la marca de inicio. Revisa sensor y DETECTA_EN.")
                return
            print("Inicio encontrado y fijado a 0°.")

        print("\nSelecciona modo de operación:")
        print("1. Medición de corriente y calibración de Kt")
        print("2. Control Torque")
        choice = input("Elige una opción entre 1 y 2: ").strip()

        ui = ConsoleRunner(rig)
        dispatch = {"1": ui.run_open_loop}
        dispatch.get(choice, ui.run_closed_loop)()
    finally:
        rig.shutdown()


bootstrap()