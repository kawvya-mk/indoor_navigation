import numpy as np


WALKING_AREA_START = 0.40

BLOCKED_THRESHOLD = 0.70
CAUTION_THRESHOLD = 0.45


def calculate_free_space(depth_map):

    height, width = depth_map.shape

    y_start = int(height * WALKING_AREA_START)

    walking_area = depth_map[y_start:height, :]

    left_end = int(width * 0.33)
    right_start = int(width * 0.66)

    left = walking_area[:, :left_end]
    center = walking_area[:, left_end:right_start]
    right = walking_area[:, right_start:]

    left_score = float(np.median(left))
    center_score = float(np.median(center))
    right_score = float(np.median(right))

    return {
        "LEFT": left_score,
        "CENTER": center_score,
        "RIGHT": right_score
    }


def classify_free_space(scores):

    status = {}

    for direction, score in scores.items():

        if score >= BLOCKED_THRESHOLD:
            status[direction] = "BLOCKED"

        elif score >= CAUTION_THRESHOLD:
            status[direction] = "CAUTION"

        else:
            status[direction] = "FREE"

    return status


def get_free_space(depth_map):

    scores = calculate_free_space(depth_map)

    status = classify_free_space(scores)

    return {
        "scores": scores,
        "status": status
    }


def apply_detected_obstacles(free_space, detections):

    status = free_space["status"].copy()

    scores = free_space["scores"].copy()

    for detection in detections:

        position = detection.get(
            "position",
            "CENTER"
        )

        proximity = detection.get(
            "proximity_label",
            "FAR"
        )

        if position not in status:
            continue

        if proximity == "NEAR":

            status[position] = "BLOCKED"

        elif proximity == "MEDIUM":

            if status[position] == "FREE":

                status[position] = "CAUTION"

    return {
        "scores": scores,
        "status": status
    }


def choose_direction(free_space, previous_action="CONTINUE"):

    status = free_space["status"]

    scores = free_space["scores"]

    left = status["LEFT"]
    center = status["CENTER"]
    right = status["RIGHT"]


    # ==================================================
    # 1. CENTER IS CLEAR
    # ==================================================

    if center == "FREE":

        return "CONTINUE"


    # ==================================================
    # 2. CENTER BLOCKED
    # ==================================================

    # If currently moving LEFT and LEFT is still safe,
    # keep moving LEFT.
    if previous_action == "MOVE_LEFT":

        if left != "BLOCKED":

            return "MOVE_LEFT"

        # Left became blocked.
        # Try right.
        if right != "BLOCKED":

            return "MOVE_RIGHT"

        return "STOP"


    # If currently moving RIGHT and RIGHT is still safe,
    # keep moving RIGHT.
    if previous_action == "MOVE_RIGHT":

        if right != "BLOCKED":

            return "MOVE_RIGHT"

        # Right became blocked.
        # Try left.
        if left != "BLOCKED":

            return "MOVE_LEFT"

        return "STOP"


    # ==================================================
    # 3. NO PREVIOUS AVOIDANCE DIRECTION
    # ==================================================

    if left == "BLOCKED" and right == "BLOCKED":

        return "STOP"


    if left != "BLOCKED" and right == "BLOCKED":

        return "MOVE_LEFT"


    if right != "BLOCKED" and left == "BLOCKED":

        return "MOVE_RIGHT"


    # ==================================================
    # 4. BOTH SIDES AVAILABLE
    # ==================================================

    if left != "BLOCKED" and right != "BLOCKED":

        if scores["LEFT"] < scores["RIGHT"]:

            return "MOVE_LEFT"

        elif scores["RIGHT"] < scores["LEFT"]:

            return "MOVE_RIGHT"

        else:

            return "SLOW_DOWN"


    return "STOP"