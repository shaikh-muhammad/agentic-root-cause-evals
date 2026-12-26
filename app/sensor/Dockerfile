# Source only, on top of the local image from "make setup". Needs no network.
FROM agentic-root-cause-evals-sensor-deps:local
RUN --network=none install -d -o 10001 -g 10001 /data
WORKDIR /srv
COPY app/sensor/arc_sensor ./arc_sensor
USER 10001:10001
CMD ["python", "-m", "arc_sensor", "run"]
