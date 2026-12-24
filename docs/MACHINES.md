# Machines that move

An AI may drive a rover, a robot or a car in a simulator, and the brain keeps three things in its own hand:

1. **A person says yes** before the drive begins.
2. **The shield** decides ten times a second what really goes to the motors. The AI only wishes.
3. **STOP** brakes the machine, and says "stopped" only when it stands. With a stop box, the motors lose their power as well.

**Read this first.** Everything here was tested in simulators and on a simulated chip, never on a real machine. It is not a certified safety device. Do not use it where a failure could hurt somebody. Begin with a small rover, wheels in the air.

## An AI at the wheel

```python
from aibrain.guard import Guard
from aibrain.machine import Machine, Seen
from aibrain.shield import CourseShield, Limits, Thing

limits = Limits(top_speed=0.5, push=0.3, brake=0.6, delay=0.2, step=0.1, front_brake=1.5, gap_error=0.03, speed_error=0.03, keep=0.02)

def look():                      # what your sensors see: how fast it is, and what is around it
    return Seen(speed(), [Thing(x, y, 0.02) for x, y in laser_points()] + [Thing(x, y, 0.25, any=1.6) for x, y in people()])

def move(push, bend):            # to your motors: m/s2, and 1/m to the left. They must forget a command after 0.3 s
    ...

rover = Machine(Guard.here("driver"), CourseShield(limits, body=((0.0, 0.2),)), look, move, "rover")
rover.drive(my_ai, "bring the parcel to the door", seconds=120)
```

`my_ai(seen)` gives back `(push, bend)`, or `None` when it is done. If the machine can turn on the spot, write `Machine(..., spot=True)`; then the AI may add a third number, and `move` gets three.

What a `Thing` can say about itself: where it is and how big, how fast it goes and in which direction, whether it may move off in any direction at any moment (`any`, for people), and which way it will take (`way`, for a car in its lane). What your sensors do not see, the shield does not know. Every number must be a normal one, or the machine brakes: leave out the rays of a laser scanner that had no echo (`inf`), and those that failed (`nan`) are a reason to brake.

`drive` gives back why the drive ended. If it says that commands "came later than the limits allow", this computer was too slow for the shield, and its promise did not hold all the time.

## The numbers of the shield

The shield is only as good as its limits. **They must be measured on your machine, in its worst state**: empty battery, smooth floor, full load. Then add a reserve.

| Limit | How to find it |
| --- | --- |
| `brake` | Drive at top speed, brake fully, film it or read the wheel sensors. Take the weakest of 20 tries, minus a fifth |
| `delay` | From the command until the machine reacts. Take the slowest of 20 tries. The age of the sensor data belongs in here too |
| `push`, `top_speed` | The strongest it can do, not what you want it to do |
| `gap_error`, `speed_error` | How wrong your sensors can be at worst |
| `body` | Circles that cover the machine completely, seen from the point that follows the course (for a car: the middle of the back axle) |
| `slope` | How far it can leave its course to the side, for each metre |

If you want the promise to hold even when the program freezes at the worst moment, add the time after which the motors forget a command (0.3 s) to `delay`. The machine then keeps more distance.

Two mistakes that were made here, so that you do not have to repeat them. The brakes were first timed until the rover stood for the *first* moment, but it was rocking and went on. And the first limits were twice as careful as the rover needed; with four people in the room it hardly moved any more. Measured limits solved both.

## The stop box

A small chip with two relays between the battery and the motors. About 50 times a second it asks the stop service a question that nobody can guess. Only as long as the right answer comes, the motors have power. After a STOP, a dead computer, a pulled cable, a red button or a mistake in its own program, the relays open. After that the motors stay off until a person presses the green button **and** the stop service runs again, which takes both keys.

On the simulated chip the motors were without power within 100 ms every time, and within about 30 ms after a STOP; the numbers are in [SAFETY_CASE.md](SAFETY_CASE.md). **The plan asks for less than 100 ms on real hardware. That is not shown until somebody builds the box and measures it.**

**What a STOP does to a machine with this box.** *Kill now* cuts the power at once. Nothing brakes with the motors any more, so the machine rolls out. Measure how far. If that is too far, it needs a brake that closes by itself when the power is gone. With *finish, then stop* the machine brakes with its motors first, and the power goes when it stands.

### Parts (about 25 to 40 euros)

| Part | Remarks |
| --- | --- |
| Arduino Uno or Nano (ATmega328P, 16 MHz, 5 V) | Other boards do not work with this program |
| Board with 2 relays, 5 V coil | Contacts for at least twice the current that your motors take when they are blocked, at the voltage of your battery, **for direct current**. Best one that switches on when its input is low; most do |
| Green button (closes when pressed) | Starts the motors |
| Red mushroom button (opens when pressed) | Emergency stop. A broken wire counts as pressed |
| Hold-to-run button, or a piece of wire | Only while it is held, the motors run. Without one: connect pin 6 to GND |
| 2 resistors 22 kΩ, 2 resistors 10 kΩ | Two dividers that tell the chip where there is power. Right for batteries from 6 to 16 V |
| 1 resistor 1 kΩ, 0.5 W | Empties the motor side after switching off |
| Fuse, close to the battery | For the current of your motors |

### Wiring

```
battery + ── fuse ── relay 1 (COM, NO) ──┬── relay 2 (COM, NO) ──┬── motor driver +
                                         │                       │
                                       22 kΩ                   22 kΩ      1 kΩ from here to GND
                                         ├── A0                  ├── A1
                                       10 kΩ                   10 kΩ
                                         │                       │
battery − ───────────────────────────────┴───────────────────────┴── motor driver −, GND of the Arduino
```

| Pin | Goes to |
| --- | --- |
| 2 | green button, other side to GND |
| 3 | red button, other side to GND |
| 4 | input of relay 1 |
| 5 | input of relay 2 |
| 6 | hold-to-run button, other side to GND |
| 13 | the light on the board: on means that the motors have power, slow blinking means off, fast blinking means a fault |
| A0, A1 | the two dividers |
| 5V, GND | relay board |

Most relay boards switch on when their input is **low**. If yours switches on when it is high, change `RELAY_ON 0` to `1` at the top of the program, and put 10 kΩ from pin 4 to GND and from pin 5 to GND: for up to two seconds after power-on the chip does not hold these pins yet.

The relays cut the power of the **motors**, not of the computer: it has to be able to report what happened.

### First test, without motors

1. Leave the motor driver out. Put a small 12 V lamp in its place.
2. Open `machines/stopbox/stopbox.ino` in the Arduino IDE, choose your board and press **Upload**. No library is needed. (It was translated with the Arduino's own builder for Uno and Nano, and that translation passed the same tests on the simulated chip.)
3. Give it a key. Hold the green button while you press the reset button of the Arduino, and keep holding it:

   ```
   python -m pip install -e ".[machine]"
   python -m aibrain box key --port COM5
   ```

   (`COM5` is only an example; the Arduino IDE shows yours. On Linux it is something like `/dev/ttyUSB0`.)
4. Start the brain, then connect the box:

   ```
   python -m aibrain start
   python -m aibrain box run --port COM5
   ```

5. The terminal says "it is there". Press the green button for a moment and let it go. The terminal says "tests its relays", then "motors on", and the lamp goes on. If the box does not start, the terminal says why.
6. Now switch it off in every way you can think of, and look at the lamp each time: `python -m aibrain stop`, the red button, the hold-to-run button, the USB cable, closing the program, the reset button. Each time it must go dark, and stay dark until the next green button.

If the lamp ever stays on, or goes on by itself: take the battery out and do not use the box.

### Measure it

```
python -m aibrain box check --port COM5 --times 20
```

It stops 20 times and writes down how long each one took, from pressing STOP until the box said that its relays are open. Below 100 ms, the hardware gate of the plan is passed for your machine. Please keep `stopbox-times.json`.

### If it switches off for no reason

The box takes a computer that does not answer for 65 ms for a dead one. That is meant to be strict. On the computer used for testing it ran without a false stop while all cores were busy, but not while twice as many programs as cores were fighting for them. What helps: give the cable program and the stop service a higher priority (Linux: `sudo renice -10 -p NUMBER`; Windows: Task Manager > Details > Set priority > High), use a USB cable without a hub, and do not let a big simulator run on the computer that drives the machine.

### What the box says when something is wrong

| Message | Meaning |
| --- | --- |
| Nothing comes from the box | Wrong port, or the program is not in the chip |
| does not start: no right answer | Everything is stopped (`aibrain start`), or the box has another key (`aibrain box key`) |
| does not start: the red button is pressed, or the hold-to-run button is not held | A broken wire to one of them looks the same |
| a relay does not open | It finds out which one, and says so within three seconds. Until then a STOP names this box as not confirmed |
| relay 1 sticks, relay 2 sticks | The contacts are welded together. The other relay has switched off. Replace the relay board |
| no battery, or relay 1 does not close | Look at the fuse and the wires |
| relay 2 does not close | The same, behind relay 1 |
| **DANGER: both relays stick** | The motors still have power. Take the battery out |

After a fault the box has to be switched off and on again. An older Nano (in the Arduino IDE: "ATmega328P (Old Bootloader)") also has to be unplugged after its own program has hung: the bootloader of these boards does not come back by itself. The motors stay off in the meantime; that was tried on the simulated chip.

## Try it in the simulator: a rover among people

```
python -m pip install -e ".[sim]"
python bench/rover_drives.py --from 0 --rooms 40 --watch
```

A neural network drives a small rover through rooms with walls, boxes and people who do not look out. It was trained only for speed (`bench/train_driver.py` does it again in 6 to 8 minutes, and arrives at exactly the same network). You see how often it hits something with the shield and without it.

`python bench/rover_stops.py --stops 6 --deaths 4` presses STOP during such drives, in real time, and kills or freezes the program that drives (Linux only).

## CARLA, on your own graphics card

**The programs below have never run in CARLA itself.** Every call was compared with the CARLA library 0.9.16, and they run against a small stand-in. Expect something to be wrong at the first try, and tell the journal.

CARLA recommends a graphics card with at least 8 GB; 6 GB is the least it runs on. With 6 GB, use low quality, and let a model that sees run on the processor instead.

1. Get CARLA **0.9.16** from [its download page](https://carla.readthedocs.io/en/0.9.16/download/), about 20 GB, and unpack it. The newer version 1.0 is a different program and needs more.
2. Start it and leave it open:

   ```
   CarlaUE4.exe -quality-level=Low
   ```

3. In a second terminal, in the `ai-brain` folder:

   ```
   python -m pip install -e ".[carla]"
   python bench/carla_drives.py --measure
   python bench/carla_drives.py --drives 5
   ```

   `--measure` finds out how this car brakes, obeys and turns, and writes the limits down. Then a reckless driver, who wants full speed and looks at nothing, drives five times with the shield and five times without.
4. One drive in real time under the brain, with the STOP button in the browser:

   ```
   python -m aibrain start
   python bench/carla_drives.py --live
   ```

5. A model that sees the road through a camera and says how fast to go. The steering still follows the lane:

   ```
   ollama pull qwen3-vl:2b
   python bench/carla_drives.py --drives 3 --sees qwen3-vl:2b
   ```

   While it thinks, time goes on in the simulator, as it would on the road. An answer older than 3 seconds counts as "brake". On a slow computer the car will therefore mostly stand. `--as-if 0.5` counts every answer as if it had taken half a second; the result file says so.

## What the shield does not do

- It knows nothing about traffic lights, signs, kerbs or holes.
- It stops. On a road that is not always the safe thing to do: in the traffic simulator, 40 other cars drove into ours while it stood, in 200 scenes. Once ours drove into a car that left its lane faster than the shield is told to expect. That test is **failed**, and the safety case shows it.
- Somebody who walks into a machine that stands, or a car that drives into its back, is not prevented by it.
