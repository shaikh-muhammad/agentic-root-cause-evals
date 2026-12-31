"""Plays one scenario in place of the agent, in the agent's own container.

python -m tests.grader.play NAME
"""

import os
import sys

from agent.tools.__main__ import attempt_from
from tests.grader.scenarios import Player, by_name

if __name__ == "__main__":
    attempt = attempt_from(os.environ)
    by_name(sys.argv[1]).play(Player(attempt))
    attempt.close()
