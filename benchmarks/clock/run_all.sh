#!/bin/sh
cd ~/pilot/diag && python3 -u run_diag.py --cpus 0,2,4,6 >> diag.log 2>&1
cd ~/pilot/clock && python3 -u run_clock.py --cpus 0,2,4,6 >> clock.log 2>&1
