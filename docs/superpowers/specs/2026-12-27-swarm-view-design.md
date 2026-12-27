# The Swarm inside DevSquad

Status: waiting for approval. 27 December 2026.

## Why
DevSquad Swarm is a 3D page that replays 80 recorded test runs. It's public, and it stays that way. This design also brings it into DevSquad, where it shows **your own runs while they happen**. The public page impresses in a minute, and the product shows that it's more than a demo.

## What you'll see
DevSquad's menu on the left gets a new entry, **Swarm**. It takes the place of the office in the middle of the window. The menu, the buttons at the top and the chat stay where they are. You type a task in the chat as always, and all 320 robots act out that one run right beside it:

| DevSquad is... | The robots form... | The headline says... |
| --- | --- | --- |
| planning | the ball | Apex plans your task |
| writing the test | the wall | Gamma writes a test that has to fail first |
| writing the code | the tower | Alpha writes the code |
| running all tests | the wall again | Gamma runs all your tests |
| repairing | the wheel, with sparks | A test failed. Alpha fixes the code, try 1 of 3 |
| reviewing | the eye | Apex reads the change with fresh eyes |
| packing | the open hand | Delta packs it up for you |
| finished, proven | the giant, thumb up | Proven. Your change is ready for you |
| finished, not proven | the giant, hands on hips | Not proven, and the reason |

- Below the headline stands your task, and always this line: **"320 robots act out this one run."**
- Click any robot, and the four agents stand in front of you with what each one said.
- Every finished run lights up one room of the building, up to the last 100. Click a room to replay that run.
- At the end, a button opens the Review Desk. You approve the change there, as before.
- **Full screen** shows the Swarm alone. **My runs** lists them all.

**When nothing is running,** the robots stand in the building. You can replay your last run, or type a task in the chat.
**Before your first run,** it plays the 80 recordings, clearly labelled "Example, not your runs".

## Rules
- **Never pretend.** Every shape stands for a step that DevSquad really recorded. Nothing is made up to fill a gap. A run with fewer steps, such as `devsquad fix`, shows fewer shapes.
- **No red.** A run that isn't proven is shown calmly, with its reason in words.
- **A shape stays for at least four seconds,** also if the step was faster. If the show falls behind, it catches up, but it never leaves out a repair.
- **A long step stays alive:** the shape keeps moving, and the page says how long the step has taken.
- **If a run stops or crashes,** the robots walk home and the page says why. If there's no news for five minutes, it says that too.
- **Two runs at once:** it stays with the first, and offers the other when that one ends.
- **Everything stays on your computer.** The page loads nothing from the internet.
- **The AI model comes first.** Only one 3D scene is loaded at a time: the office makes room for the Swarm. It draws less often while a run is going on, and stops when you can't see it.
- Without 3D graphics, the same story is told in words. With "reduce motion" switched on, nothing flies.

## What it doesn't do
- It doesn't show what teammates' computers are doing. That could come later.
- You can't approve, stop or start work from it. DevSquad does that.
- The public page doesn't change.

## How it's built
- **One copy, two uses.** The Swarm moves from the private dashcam project into this repository, with the Blender scripts that made the robots. The public page is made from the same files. If no DevSquad answers behind the page, it plays the 80 recordings.
- It moves without its old history, because that still contains a photo that was taken out.
- **It reads what DevSquad already records about every run.** So runs from the command line and from `devsquad swarm next` show up as well. The page asks for news once a second.
- It works with both of DevSquad's servers, and only for the person at this computer, like the rest of DevSquad.
- What agents write is shown as text, never as code.
- **"Bug Swarm" becomes "Bug fixer"** in the menu and the documents, so that "Swarm" means one thing on the screen.
- DevSquad grows by about 4 MB.
- It becomes version 0.10.0, after 0.9.1.

## Ways that were considered
1. **The whole swarm acts out one run (chosen).** Cinematic from the first run, and readable from across the room. The most work, and it has to say clearly that it's one run.
2. **Only the four robots, up close.** Easy to follow and less work, but without the wheel, the hand and the giant.
3. **The building fills up, one room per run.** The least work, but it looks empty for weeks.

The chosen way keeps the best of the other two: the four up close after a click, and a lit room for each run.

## It's done when
- A real DevSquad run plays from plan to giant without anybody touching the page, also with a repair in between, and also for a run that isn't proven or crashes.
- A run from the command line shows up without a restart.
- Nothing overlaps on the 18 screen sizes that are checked today.
- The public page looks the same as before.
- On a Mac with 8 GB, a run takes at most a tenth longer with the page open. This has to be measured on a real Mac.
- All of DevSquad's tests pass.

## Left to the builder
How the news is asked for and stored on the page, how the robots move from one shape to the next, the exact timing, and the wording of small texts, in the plain style of the page.
