# Source only, on top of the local image from "make setup". Needs no network.
FROM agentic-root-cause-evals-api-deps:local
RUN --network=none install -d -o 10001 -g 10001 /data
WORKDIR /srv
COPY app/api/arc_api ./arc_api
USER 10001:10001
CMD ["python", "-m", "arc_api"]
