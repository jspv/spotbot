# Sit, stand and lie down: test script

Approved by the owner on 2027-01-01.

**Why:** the first whole-body movement, and the first time the legs carry weight.
**What:** `tools/sit_stand.py` goes Resting, Sit, Stand, Resting. Enter starts the next move.

## Goals
- Sit like a dog: front legs up, rear legs still folded, body pitched up about 25°. Then stand level, then lie down.
- All four feet stay planted. The body moves smoothly, and joint angles are calculated from it.
- Space cuts servo power at any moment. The robot then drops. `q` lies down first, then cuts power.
- The whole path is checked before power comes on: joint limits, foot against shoulder, front leg
  against rear leg, knees above the floor, balance.
- `-t` uses the simulator.

Not included: walking, turning, sideways movement, the gyro. The app's own screens don't change.

## Approaches
1. **Move the body over planted feet** (chosen). Needs leg geometry, which the collision check needs anyway.
2. Blend between saved poses. Simpler, but the feet would drag with weight on them.

## Geometry
From the SpotMicroESP32 drawings; the owner confirmed the robot has these dimensions. Hip to knee pivot is
107 mm along the casing and 30 mm across, knee to foot axis 118.5 mm, foot radius 20 mm, hips 207.5 mm
apart. The pivot is in front of the casing when it points straight down (inferred from the drawing).
Legs are treated as 20 mm thick either side, an estimate. Weight is assumed to be midway between the hips.

## Safety
- It builds on `CalibrationSession`, so it has the same start order, power rules and checks for servos switching
  off. The app's watchdog releases the relay if the script dies.
- After 10 idle minutes it lies down before cutting power, instead of dropping.
- A delay in the program pauses the movement; it never makes the robot catch up.
- It refuses to start with an unmeasured or repaired joint.
- Order of first runs: simulator, propped up with the legs free, then on the floor with hands ready.

## Changes after the first run on the robot, 2027-01-01
It worked propped up and on the floor. The owner asked for:
- **A full sit:** front legs as straight as they go with the feet planted (knees at 161°), body pitched 34°.
- **Standing up by shifting the weight first:** the front drops and the body slides forward, then the rear
  legs lift, then the front.
- **A slightly higher stand:** 190 mm from foot axis to hip, up from 170 mm.

## Standing moves
The step before walking, asked for by the owner once sitting and standing worked. While standing:
- `b` moves the body forward, back, left, right, down and up, with all feet planted.
- `f` leans away from one foot, lifts it 30 mm and puts it back. That leaves at least 50 mm of balance margin on
  the other three. It assumes the weight is in the middle of the body.
- The collision check still looks from the side only, so it doesn't allow for legs at different sideways angles.

**The fall.** On the floor at speed 4, all four feet lifted the first time. The second time, the robot fell over
backwards while leaning to lift a front foot. Speed only limited the joints, and by calculation momentum
left just 9 to 14 mm of margin at that speed. Since then:
- Moves are slowed so that momentum never uses more than 15 mm of margin.
- For a front foot it leans back 25 mm instead of 40, and sideways 45 mm.
- On the robot, `~/sit_stand.log` records each move, its speed and how long it took.
