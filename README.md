# Control PI de Torque con ESP32 (MicroPython)

Sistema de control de corriente/torque en lazo cerrado para motor DC utilizando un ESP32 con MicroPython, driver de potencia (tipo BTS7960/IBT-2), encoder incremental, sensor de inicio (homing) infrarrojo y sensor de corriente ACS712.

---

## Requisitos de Software

Para desarrollar, cargar y ejecutar este proyecto necesitas instalar lo siguiente en tu computadora:

1. **Python 3.x**
   - Descárgalo desde [python.org](https://www.python.org/downloads/).
   - *Importante en Windows:* Marca la casilla **"Add Python to PATH"** durante la instalación.

2. **Visual Studio Code**
   - Descárgalo desde [code.visualstudio.com](https://code.visualstudio.com/).

3. **Extensiones de VS Code**
   - **Python** (`ms-python.python`)
   - **Pylance** (`ms-python.vscode-pylance`)
   - **MicroPico** (`paulober.pico-w-go`)

4. **Driver USB-Serial (según tu placa ESP32)**
   - Si Windows no detecta el puerto COM al conectar el ESP32, instala el driver correspondiente al chip de tu placa:
     - **CP2102** (Silicon Labs): CP210x Universal Windows Driver.
     - **CH340**: Driver CH341SER.

5. **Herramienta para flashear MicroPython (`esptool`)**
   En la terminal de VS Code o PowerShell, ejecuta:
   ```bash
   pip install esptool
   ```

6. **Firmware de MicroPython para ESP32**
   - Descarga el archivo `.bin` más reciente para tu modelo de ESP32 desde [micropython.org/download/esp32](https://micropython.org/download/esp32/).

---

## Instalación del Firmware en el ESP32

1. **Borrar la memoria flash (primera vez):**
   ```bash
   esptool.py --port COMX erase_flash
   ```
   *(Reemplaza `COMX` por tu puerto, por ejemplo `COM3` en Windows o `/dev/ttyUSB0` en Linux).*

2. **Cargar el firmware de MicroPython:**
   ```bash
   esptool.py --chip esp32 --port COMX --baud 460800 write_flash -z 0x1000 ESP32_GENERIC-XXXX.bin
   ```

---

## Configuración de VS Code (Pylance + MicroPico)

1. Abre la carpeta del proyecto en VS Code.
2. Presiona `Ctrl + Shift + P` y ejecuta:
   - **`MicroPico: Configure project`**
   *(Esto genera automáticamente la carpeta `.vscode/` y descarga los **stubs** de MicroPython para que Pylance reconozca módulos como `machine`, `micropython` y `time.ticks_ms` sin marcar errores de importación).*

3. **Configuración recomendada (`.vscode/settings.json`):**
   Si deseas ajustar manualmente los avisos de Pylance y la conexión de MicroPico, asegúrate de que tu archivo `.vscode/settings.json` incluya lo siguiente:
   ```json
   {
     "python.languageServer": "Pylance",
     "python.analysis.typeCheckingMode": "basic",
     "python.analysis.diagnosticSeverityOverrides": {
       "reportMissingModuleSource": "none"
     },
     "micropico.openOnStart": true,
     "micropico.syncAllFileTypes": true
   }
   ```
   > **Nota:** No sobrescribas las rutas `python.analysis.extraPaths` o `typeshedPaths` que genera automáticamente `MicroPico: Configure project`, ya que son las que le indican a Pylance dónde están los *stubs* de MicroPython.

4. **Ejecución y gráficas:**
   - Conecta el ESP32 por USB y verifica en la barra inferior de VS Code que MicroPico muestre la placa conectada.
   - Usa **Run** para ejecutar el script directamente en la placa, o **`MicroPico: Upload file to Pico`** (puedes renombrarlo a `main.py` si deseas que arranque automáticamente al encender).
   - Abre el **Plotter** de MicroPico para graficar en tiempo real la salida CSV (`Corriente_A,Torque_Estimado_Nm` y `Torque_Objetivo_Nm,Torque_Estimado_Nm`).

---

## Dependencias de MicroPython

El proyecto **no requiere instalar paquetes externos** (`mip` o `upip` en el ESP32). Utiliza únicamente módulos nativos incluidos en el firmware estándar de MicroPython para ESP32:

| Módulo | Componentes utilizados | Uso en el proyecto |
| :--- | :--- | :--- |
| `machine` | `Pin`, `PWM`, `ADC`, `disable_irq`, `enable_irq` | Control PWM del driver, lectura analógica del ACS712, sensor IR y lectura atómica de interrupciones del encoder. |
| `micropython` | `@micropython.native` | Aceleración de la rutina de interrupción (`ISR`) del encoder. |
| `time` | `ticks_us`, `ticks_ms`, `ticks_diff`, `sleep_ms` | Antirrebote del encoder, cálculo de `dt` para el lazo PI y control del periodo de muestreo. |
| `sys` | `stdin` | Lectura de comandos (PWM o torque objetivo) desde la consola serial. |
| `select` | `poll`, `POLLIN` | Lectura no bloqueante de la entrada serial sin detener el lazo de control. |

*(En PC únicamente se requiere `esptool` para flashear el firmware; no se necesitan librerías adicionales en Python).*

---

## Conexión de Hardware (Pines)

| Componente | Señal | Pin ESP32 |
| :--- | :--- | :---: |
| Driver Motor | `RPWM` | GPIO 25 |
| Driver Motor | `LPWM` | GPIO 26 |
| Driver Motor | `R_EN` | GPIO 27 |
| Driver Motor | `L_EN` | GPIO 14 |
| Encoder | Canal A | GPIO 32 |
| Encoder | Canal B | GPIO 33 |
| Sensor ACS712 | Salida (`OUT`) | GPIO 34 |
| Sensor IR (Cero) | Señal (`DO`) | GPIO 18 |

> **Nota sobre el ACS712:** El código actual está configurado con sensibilidad `0.185` (ACS712-05B) y alimentación directa de 3.3V. Si utilizas la versión de **30A**, ajusta `ACS_SENS = 0.066` en la clase `Config`. Se recomienda alimentar el módulo a 5V con un divisor de voltaje hacia el GPIO 34 para mayor estabilidad.

---

## Notas Técnicas y Mejoras Recomendadas

* **Sensibilidad del ACS712:** `0.185 V/A` corresponde al modelo **ACS712-05B (5A)**. Si tu sensor es el de **30A**, su sensibilidad nominal a 5V es `0.066 V/A`. Usar `0.185` en un sensor de 30A hará que la lectura sea ~2.8 veces menor a la real y que el controlador PI inyecte más corriente de la debida.
* **Alimentación del ACS712:** El sensor está diseñado para operar entre `4.5V` y `5.5V`. Alimentarlo directo a `3.3V` aumenta el ruido y la deriva del offset. Se recomienda alimentarlo a **5V** (`VIN`) y usar un divisor de voltaje hacia el GPIO 34 para no exceder 3.3V.
* **Calibración del ADC del ESP32:** `adc.read()` con `ATTN_11DB` no es totalmente lineal en los extremos. Para lecturas más precisas en MicroPython, se recomienda sustituirlo por `adc.read_uv()`, que usa la calibración interna de fábrica (`eFuse`) del chip:
  ```python
  def sample_volts(self):
      total_uv = sum(self.adc.read_uv() for _ in range(self.cfg.ACS_N))
      return (total_uv / self.cfg.ACS_N) / 1_000_000.0
  ```
* **Control PI y Encoder:** El integrador cuenta con *anti-windup* básico limitado a `[-100, 100]`. El encoder está configurado por interrupción con antirrebote de `30 µs`, aunque actualmente su posición (`snapshot_pos()`) no se utiliza dentro de los lazos de `run_open_loop()` ni `run_closed_loop()`.

---

## Arquitectura del Código (OOP)

El código está organizado en tres clases principales para facilitar su mantenimiento:

* **`Config`:** Concentra pines, frecuencia PWM (`20 kHz`), periodo de muestreo (`40 ms`), ganancias del controlador (`Kp = 18.0`, `Ki = 45.0`), constante de torque (`KT = 0.2317`) y parámetros del encoder/ACS712.
* **`MotorRig`:** Encapsula el hardware (driver PWM, lectura ADC, interrupción del encoder, *homing* con sensor IR, filtro pasa-bajas y actualización del controlador PI).
* **`ConsoleRunner`:** Gestiona la comunicación serial no bloqueante (`select.poll`), el bucle de muestreo constante (`_tick_loop`) y los dos modos de operación.

---

## Modos de Uso

Al ejecutar el script, el sistema calibrará el offset del sensor de corriente, buscará la posición de inicio (0°) con el sensor infrarrojo y mostrará el menú en la consola de MicroPico:

1. **Medición de corriente y calibración de Kt:** Control en lazo abierto ingresando un PWM de `-100` a `100`. Imprime `Corriente_A,Torque_Estimado_Nm`.
2. **Control Torque:** Control PI en lazo cerrado ingresando el torque objetivo en `N·m`. Imprime `Torque_Objetivo_Nm,Torque_Estimado_Nm`.

Para salir de cualquiera de los modos, escribe `q` o `salir` y presiona Enter.
