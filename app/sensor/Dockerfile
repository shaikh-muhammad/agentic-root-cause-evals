# Source only, on top of the local image from "make setup". Needs no network.
FROM agentic-root-cause-evals-sensor-deps:local
# New volumes copy these folders with their owners. Members of group 10001 may add
# traffic, debug files and update files, and may set the clock. Nothing else.
RUN --network=none install -d -o 10001 -g 10001 /data /data/disk /data/disk/files \
    && install -d -o 10001 -g 10001 -m 0700 /data/state \
    && install -d -o 10001 -g 10001 -m 2775 \
       /data/disk/debug /data/disk/updates /data/inbox /clock
WORKDIR /srv
COPY app/sensor/arc_sensor ./arc_sensor
USER 10001:10001
CMD ["python", "-m", "arc_sensor", "run"]
