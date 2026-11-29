import os
import sys
import time
import random
import pyautogui

try:
    
    import pydirectinput
    inp = pydirectinput
    USING_DIRECTINPUT = True
except Exception:
    inp = pyautogui
    USING_DIRECTINPUT = False

IMAGES = ["play.png", "more.png", "lobby.png"]

CONFIDENCE = 0.8
TIMEOUT = 15                # seconds to wait for each image to appear
START_DELAY = 5
DELAY_AFTER_ESC = 1.0
DELAY_BETWEEN = (0.8, 1.5)  # random pause after each click
AFTER_FIRST_CLICK = 690    # wait after the first click (15 minutes, includes loading)
AFTER_LAST_CLICK = 8.0      # wait after the last click
LOOP_WAIT = 0               # extra wait before the next round (0 = start again right away)

# ---- Where to look: search an image only in one corner of the screen (faster, fewer false matches) ----
# corners: "top-left", "top-right", "bottom-left", "bottom-right"; images not listed use the whole screen.
# Run `python click_sequence.py regions` to save regions.png and see the search areas on your screen.
IMAGE_CORNERS = {
    "more.png": "top-right",
    "lobby.png": "top-right",
    "continue.png": "bottom-right",
    "skip.png": "bottom-right",
}
CORNER_SIZE = (0.4, 0.4)    # size of a corner area as a fraction of the screen (width, height)

# ---- Clicking: delays so the game registers every click
SPOT_DELAY = (0.4, 0.9)     # random pause after spotting an image, before the mouse moves (button may still be appearing)
MOVE_TIME = 0.3             # seconds the mouse takes to glide to the button
HOVER_DELAY = (0.3, 0.6)    # random pause with the mouse on the button, before the click
CLICK_HOLD = 0.1            # seconds the mouse button is held down

# ---- Recovery: what happens when an expected image is not found ----
# 1) look for EVERY image (play, more, lobby) and click the first one found, then continue from there
# 2) if none of them is on screen: press ESC and go for more -> lobby
RECOVERY_SCAN_TIME = 5      # seconds to look for any of the images before pressing ESC
MAX_RECOVERY = 5            # recovery attempts in a row before the script stops (0 = never stop)

# ---- again.png checker: runs in EVERY wait and search loop of the script ----
# When again.png shows up it is clicked, play.png is skipped, the script waits for
# the game to load (LOAD_TIME) and then carries on as if play.png had just been clicked
# (W held, jumping, camera, full wait timer restarted).
AGAIN_IMAGE = "again.png"   # None = off
CHECK_INTERVAL = 0.5        # seconds between checks
AGAIN_COOLDOWN = 45         # after clicking, ignore again.png for this long (game is loading)
AGAIN_REGION = None         # optional (left, top, width, height) to search only part of the screen = faster
                            # e.g. AGAIN_REGION = (800, 600, 400, 300)

#image click clicked whenever they show up, in EVERY wait and search loop
CLICK_ALWAYS = ["continue.png", "skip.png"]   # [] = off
CLICK_COOLDOWN = 3          # seconds before the same image can be clicked again

# Anti-AFK 
ANTI_AFK = True
LOAD_TIME = 45              # seconds to wait for the loading screen before touching any keys
LOADED_IMAGE = None         # optional: screenshot of something only visible in-game (e.g. "ingame.png");
                            # if set, the script waits for it instead of using LOAD_TIME
LOAD_TIMEOUT = 180          # max seconds to wait for LOADED_IMAGE
HOLD_W = True               # hold W during the wait
REPRESS_W = True            # release and press W again on every action, in case the game missed it
AFK_INTERVAL = (5, 15)      # seconds between jump/camera actions (random)
SPACE_DOUBLE = False        # True = press space twice (double press) on every jump
NO_JUMP_IMAGES = ["glide.png"]  # if any of these is on screen (e.g. the glider prompt) the script
                            # does NOT jump; screenshots next to the script, [] = always jump
MANTLE_IMAGES = ["mantle.png"]  # after every jump: if one of these is on screen, press space again
                            # ([] = off); the glider prompt (NO_JUMP_IMAGES) always wins
MANTLE_DELAY = 0.4          # seconds to wait after a jump before checking (the prompt needs a moment)
MANTLE_RETRIES = 3          # max extra space presses per jump while the prompt is still showing
MANTLE_RETRY_DELAY = 0.5    # seconds between those retries
CAMERA_CHANCE = 0.15        # chance to rotate the camera on each action (1.0 = every time)
CAMERA_DEGREES = 95         # how far to rotate the camera
PIXELS_PER_DEGREE = 5.0     # depends on your Fortnite sensitivity/DPI -> run `python click_sequence.py calibrate`
CAMERA_ALTERNATE = True     # turn right, then left, then right... so the path doesn't loop
TURN_AROUND_CHANCE = 0.01   # chance per action (1%) to turn the camera around instead
TURN_AROUND_DEGREES = 180   # how far that turn is

pyautogui.FAILSAFE = False
if USING_DIRECTINPUT:
    pydirectinput.FAILSAFE = False

_camera_dir = 1
_again_block_until = 0.0
_click_block = {}


class AgainClicked(Exception):
    pass


def region_for(path):
    corner = IMAGE_CORNERS.get(path)
    if not corner:
        return None
    screen_w, screen_h = pyautogui.size()
    w, h = int(screen_w * CORNER_SIZE[0]), int(screen_h * CORNER_SIZE[1])
    left = screen_w - w if "right" in corner else 0
    top = screen_h - h if "bottom" in corner else 0
    return (left, top, w, h)


def click_at(pos):
    time.sleep(random.uniform(*SPOT_DELAY))
    pyautogui.moveTo(pos, duration=MOVE_TIME)
    time.sleep(random.uniform(*HOVER_DELAY))
    pyautogui.mouseDown()
    time.sleep(CLICK_HOLD)
    pyautogui.mouseUp()


def poll_clicks():
    for path in CLICK_ALWAYS:
        if time.time() < _click_block.get(path, 0):
            continue
        if try_click(path, grayscale=True):
            _click_block[path] = time.time() + CLICK_COOLDOWN
            print(f"    [{path}] found and clicked")


def poll_again():
    global _again_block_until
    poll_clicks()
    if not AGAIN_IMAGE or time.time() < _again_block_until:
        return
    try:
        pos = pyautogui.locateCenterOnScreen(
            AGAIN_IMAGE, confidence=CONFIDENCE, grayscale=True, region=AGAIN_REGION or region_for(AGAIN_IMAGE)
        )
    except pyautogui.ImageNotFoundException:
        return
    if not pos:
        return
    click_at(pos)
    _again_block_until = time.time() + AGAIN_COOLDOWN
    print(f"    [{AGAIN_IMAGE}] found and clicked -> skipping play.png, restarting wait")
    raise AgainClicked


def watchful_sleep(seconds):
    end = time.time() + seconds
    while True:
        left = end - time.time()
        if left <= 0:
            break
        poll_again()
        time.sleep(min(CHECK_INTERVAL, max(0, end - time.time())))


def try_click(path, confidence=CONFIDENCE, grayscale=False):
    try:
        pos = pyautogui.locateCenterOnScreen(
            path, confidence=confidence, grayscale=grayscale, region=region_for(path)
        )
    except pyautogui.ImageNotFoundException:
        pos = None
    if pos:
        click_at(pos)
        return True
    return False


def click_image(path, confidence=CONFIDENCE, timeout=TIMEOUT):
    end = time.time() + timeout
    while time.time() < end:
        poll_again()
        if try_click(path, confidence):
            return True
        time.sleep(0.5)
    return False


def click_any_image(timeout=RECOVERY_SCAN_TIME):
    end = time.time() + timeout
    while True:
        poll_again()
        for step, path in enumerate(IMAGES, start=1):
            if try_click(path):
                return step
        if time.time() >= end:
            return None
        time.sleep(0.5)


def wait_for_image(path, timeout, confidence=CONFIDENCE):
    end = time.time() + timeout
    while time.time() < end:
        poll_again()
        try:
            if pyautogui.locateOnScreen(path, confidence=confidence, region=region_for(path)):
                return True
        except pyautogui.ImageNotFoundException:
            pass
        time.sleep(CHECK_INTERVAL)
    return False


def turn_camera(pixels):
    steps = 15
    moved = 0
    for s in range(1, steps + 1):
        target = round(pixels * s / steps)
        step = target - moved
        moved = target
        if USING_DIRECTINPUT:
            inp.moveRel(step, 0, relative=True)
        else:
            pyautogui.moveRel(step, 0)
        time.sleep(0.02)


def rotate_camera():
    global _camera_dir
    pixels = round(CAMERA_DEGREES * PIXELS_PER_DEGREE) * _camera_dir
    if CAMERA_ALTERNATE:
        _camera_dir *= -1
    print(f"    [anti-AFK] rotating camera {CAMERA_DEGREES} degrees ({pixels:+d}px)")
    turn_camera(pixels)


def turn_around():
    pixels = round(TURN_AROUND_DEGREES * PIXELS_PER_DEGREE)
    print(f"    [anti-AFK] turning around {TURN_AROUND_DEGREES} degrees ({pixels:+d}px)")
    turn_camera(pixels)


def jump():
    inp.press("space")
    if SPACE_DOUBLE:
        time.sleep(0.12)
        inp.press("space")


def image_visible(images):
    for img in images:
        try:
            if pyautogui.locateOnScreen(img, confidence=CONFIDENCE, grayscale=True, region=region_for(img)):
                return True
        except pyautogui.ImageNotFoundException:
            pass
    return False


def jump_blocked():
    return image_visible(NO_JUMP_IMAGES)


def mantle_assist():
    if not MANTLE_IMAGES:
        return
    time.sleep(MANTLE_DELAY)
    for attempt in range(1, MANTLE_RETRIES + 1):
        if not image_visible(MANTLE_IMAGES) or jump_blocked():
            return
        print(f"    [anti-AFK] mantle prompt on screen -> jumping again ({attempt}/{MANTLE_RETRIES})")
        inp.press("space")
        time.sleep(MANTLE_RETRY_DELAY)
    if image_visible(MANTLE_IMAGES):
        print("    [anti-AFK] mantle prompt still showing, will try again on the next jump")


def afk_action():
    if HOLD_W and REPRESS_W:
        inp.keyUp("w")
        time.sleep(0.05)
        inp.keyDown("w")

    if jump_blocked():
        print("    [anti-AFK] glider prompt on screen -> not jumping")
    else:
        if MANTLE_IMAGES and image_visible(MANTLE_IMAGES):
            print("    [anti-AFK] mantle prompt still showing -> last mantle failed, jumping again")
        else:
            print("    [anti-AFK] jump")
        jump()
        mantle_assist()

    if random.random() < TURN_AROUND_CHANCE:
        turn_around()
    elif random.random() < CAMERA_CHANCE:
        rotate_camera()


def wait_for_game_load(end):
    remaining = max(0, end - time.time())
    if LOADED_IMAGE:
        print(f"    [anti-AFK] waiting for {LOADED_IMAGE} (loading screen)...")
        if not wait_for_image(LOADED_IMAGE, min(LOAD_TIMEOUT, remaining)):
            print("    [anti-AFK] loaded image not found, continuing anyway")
    else:
        wait = min(LOAD_TIME, remaining)
        print(f"    [anti-AFK] waiting {wait:.0f}s for the game to load...")
        watchful_sleep(wait)


def wait_with_anti_afk(seconds):
    if not ANTI_AFK:
        watchful_sleep(seconds)
        return
    end = time.time() + seconds

    wait_for_game_load(end)

    if HOLD_W:
        print("    [anti-AFK] holding W")
        inp.keyDown("w")
    next_action = time.time() + random.uniform(*AFK_INTERVAL)
    try:
        while time.time() < end:
            poll_again()  

            if time.time() >= next_action:
                afk_action()
                next_action = time.time() + random.uniform(*AFK_INTERVAL)

            time.sleep(min(CHECK_INTERVAL, max(0, end - time.time())))
    finally:
        if HOLD_W:
            inp.keyUp("w")
            print("    [anti-AFK] released W")


def after_click(step):
    wait = random.uniform(*DELAY_BETWEEN)
    if step == 1:
        wait += AFTER_FIRST_CLICK
    if step == len(IMAGES):
        wait = AFTER_LAST_CLICK
    print(f"    Waiting {wait:.1f}s...")

    if step == 1:
        wait_with_anti_afk(wait)
        print("    Pressing ESC...")
        pyautogui.press("esc")
        time.sleep(DELAY_AFTER_ESC)
    else:
        watchful_sleep(wait)


def run_sequence(skip_play=False):
    step = 1
    already_clicked = skip_play
    failures = 0
    while step <= len(IMAGES):
        img = IMAGES[step - 1]
        if already_clicked:
            already_clicked = False
            print(f"[{step}/{len(IMAGES)}] again.png already started the game, skipping {img}")
        else:
            print(f"[{step}/{len(IMAGES)}] Looking for {img}...")
            if click_image(img):
                failures = 0
            else:
                failures += 1
                if MAX_RECOVERY and failures > MAX_RECOVERY:
                    print(f"    Recovery failed {MAX_RECOVERY} times in a row. Stopping.")
                    return False
                print(f"    {img} not found within {TIMEOUT}s -> checking every image...")
                found = click_any_image()
                if found:
                    print(f"    Found and clicked {IMAGES[found - 1]} -> continuing from there")
                    step = found
                    failures = 0
                else:
                    print("    Nothing found -> pressing ESC, then going for more and lobby")
                    pyautogui.press("esc")
                    time.sleep(DELAY_AFTER_ESC)
                    step = 2
                    continue

        after_click(step)
        step += 1

    print("Sequence finished.")
    return True


def show_regions():
    from PIL import ImageDraw
    print("Switch to the game / menu you want to check.")
    for i in range(START_DELAY, 0, -1):
        print(f"Screenshot in {i}...")
        time.sleep(1)
    shot = pyautogui.screenshot()
    draw = ImageDraw.Draw(shot)
    labels_in_area = {}
    for path in IMAGE_CORNERS:
        region = region_for(path)
        left, top, w, h = region
        draw.rectangle([left, top, left + w - 1, top + h - 1], outline="red", width=4)
        n = labels_in_area.get(region, 0)
        labels_in_area[region] = n + 1
        draw.text((left + 12, top + 12 + 16 * n), path, fill="red")
        print(f"  {path}: {IMAGE_CORNERS[path]} -> left={left}, top={top}, width={w}, height={h}")
    shot.save("regions.png")
    print("Saved regions.png - every button should be inside the red box of its image.")


def calibrate():
    print("Calibration: switch to the game (in a match, character controllable).")
    for i in range(START_DELAY, 0, -1):
        print(f"Turning in {i}...")
        time.sleep(1)
    turn_camera(1000)
    print("Done. The camera turned 1000 px to the right.")
    print("Estimate how many degrees that was (90 = quarter turn, 180 = half, 360 = full).")
    print("Then set PIXELS_PER_DEGREE = 1000 / degrees  (e.g. 1000 / 180 = 5.56).")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "calibrate":
        calibrate()
        return
    if len(sys.argv) > 1 and sys.argv[1] == "regions":
        show_regions()
        return

    global AGAIN_IMAGE, NO_JUMP_IMAGES, MANTLE_IMAGES, CLICK_ALWAYS
    if AGAIN_IMAGE and not os.path.exists(AGAIN_IMAGE):
        print(f"Warning: {AGAIN_IMAGE} not found next to the script, again.png check disabled.")
        AGAIN_IMAGE = None
    missing = [p for p in NO_JUMP_IMAGES if not os.path.exists(p)]
    if missing:
        print(f"Warning: {', '.join(missing)} not found next to the script, "
              "the script will jump even when that prompt is showing.")
        NO_JUMP_IMAGES = [p for p in NO_JUMP_IMAGES if p not in missing]
    missing = [p for p in MANTLE_IMAGES if not os.path.exists(p)]
    if missing:
        print(f"Warning: {', '.join(missing)} not found next to the script, "
              "mantle check disabled for it.")
        MANTLE_IMAGES = [p for p in MANTLE_IMAGES if p not in missing]
    missing = [p for p in CLICK_ALWAYS if not os.path.exists(p)]
    if missing:
        print(f"Warning: {', '.join(missing)} not found next to the script, that check is disabled.")
        CLICK_ALWAYS = [p for p in CLICK_ALWAYS if p not in missing]
    if not USING_DIRECTINPUT:
        print("Warning: pydirectinput not installed (pip install pydirectinput). "
              "Games often ignore PyAutoGUI keys and camera movement.")
    print(f"Key input: {'pydirectinput' if USING_DIRECTINPUT else 'pyautogui'}")
    for path, corner in IMAGE_CORNERS.items():
        print(f"Search area: {path} only in the {corner} corner {region_for(path)}")

    for i in range(START_DELAY, 0, -1):
        print(f"Starting in {i}...")
        time.sleep(1)

    skip_play = False
    while True:
        try:
            ok = run_sequence(skip_play)
            skip_play = False
            if not ok:
                break
            if LOOP_WAIT > 0:
                print(f"Next round in {LOOP_WAIT}s...")
                watchful_sleep(LOOP_WAIT)
        except AgainClicked:
            skip_play = True


if __name__ == "__main__":
    main()