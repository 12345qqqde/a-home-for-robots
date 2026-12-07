#!/bin/bash
source /tmp/dog_env.sh
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | tail -12
