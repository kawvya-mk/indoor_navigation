REQUIRED_CONFIRMATIONS = 2
CLEAR_FRAMES_REQUIRED = 3


class AvoidanceState:

    def __init__(self):
        self.current_action = "CONTINUE"

        self.candidate_action = None
        self.candidate_count = 0

        self.clear_count = 0
        self.last_instruction = None

    def reset_candidate(self):
        self.candidate_action = None
        self.candidate_count = 0

    def update(self, new_action):

        # =========================================
        # STOP
        # =========================================
        if new_action == "STOP":

            self.clear_count = 0
            self.reset_candidate()

            self.current_action = "STOP"

            return self.current_action

        # =========================================
        # CURRENTLY STOPPED
        # =========================================
        if self.current_action == "STOP":

            self.clear_count = 0

            # A safe avoidance direction is available.
            # Confirm it quickly instead of waiting for
            # the normal clear-frame logic.
            if new_action in (
                "MOVE_LEFT",
                "MOVE_RIGHT"
            ):

                if self.candidate_action != new_action:

                    self.candidate_action = new_action
                    self.candidate_count = 1

                else:

                    self.candidate_count += 1

                if self.candidate_count >= REQUIRED_CONFIRMATIONS:

                    self.current_action = self.candidate_action

                    self.reset_candidate()

                return self.current_action

            # Center is clear.
            if new_action == "CONTINUE":

                self.clear_count += 1

                self.reset_candidate()

                if self.clear_count >= CLEAR_FRAMES_REQUIRED:

                    self.current_action = "CONTINUE"
                    self.clear_count = 0
                    self.last_instruction = None

                return self.current_action

            return self.current_action

        # =========================================
        # NORMAL CONTINUE
        # =========================================
        if new_action == "CONTINUE":

            self.clear_count += 1

            self.reset_candidate()

            if self.clear_count >= CLEAR_FRAMES_REQUIRED:

                self.current_action = "CONTINUE"
                self.clear_count = CLEAR_FRAMES_REQUIRED

            return self.current_action

        # =========================================
        # NEW AVOIDANCE ACTION
        # =========================================

        self.clear_count = 0

        if new_action == self.current_action:

            self.reset_candidate()

            return self.current_action

        if self.candidate_action != new_action:

            self.candidate_action = new_action
            self.candidate_count = 1

        else:

            self.candidate_count += 1

        if self.candidate_count >= REQUIRED_CONFIRMATIONS:

            self.current_action = self.candidate_action

            self.reset_candidate()

        return self.current_action


def action_to_instruction(action):

    if action == "CONTINUE":
        return "Continue straight."

    if action == "MOVE_LEFT":
        return "Move slightly left."

    if action == "MOVE_RIGHT":
        return "Move slightly right."

    if action == "SLOW_DOWN":
        return "Slow down."

    if action == "STOP":
        return "Stop. Obstacle ahead."

    return "Continue carefully."


def get_instruction(state, action):

    instruction = action_to_instruction(action)

    if instruction == state.last_instruction:

        return None

    state.last_instruction = instruction

    return instruction


def make_stable_decision(raw_action, state):

    stable_action = state.update(raw_action)

    instruction = get_instruction(
        state,
        stable_action
    )

    return {
        "raw_action": raw_action,
        "action": stable_action,
        "instruction": instruction
    }