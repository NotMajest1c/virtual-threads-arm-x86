#!/bin/sh
# Usage: run_http_nd.sh [cpu list for run_cloud]   (all HTTP tests, new JDK server settings)
cd ~/pilot || exit 1
FLAGS="-Dsun.net.httpserver.nodelay=true -Dsun.net.httpserver.maxIdleConnections=5000"
python3 -u run_cloud.py --java "$HOME/jdk/bin/java" --out http_nd.csv --only http_closed,http_open --rates 2000,3500,6000 --cpus "$1" --jvm="$FLAGS"
python3 -u run_probe.py --java "$HOME/jdk/bin/java" --out probe_nd.csv --only http_split --jvm="$FLAGS"
echo ALLDONE
