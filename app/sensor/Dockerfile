# Source only, on top of the local image from "make setup". Needs no network.
FROM agentic-root-cause-evals-sensor-deps:local
# New volumes copy these folders with their owners. Members of group 10001 may add
# traffic, debug files and update files, and may set the clock, the hardware facts, the
# program's versions and the certificates. The authority uses this image too.
RUN --network=none install -d -o 10001 -g 10001 /data /data/disk /data/disk/files \
    && install -d -o 10001 -g 10001 -m 0700 /data/state \
    && install -d -o 10001 -g 10001 -m 2775 \
       /data/disk/debug /data/disk/updates /data/inbox /data/program /clock /hardware \
       /authority /certificates/api /certificates/sensor-01 /certificates/sensor-02
WORKDIR /srv
COPY app/sensor/arc_sensor ./arc_sensor
USER 10001:10001
CMD ["python", "-m", "arc_sensor", "run"]
