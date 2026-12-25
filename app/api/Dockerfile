# Source only, on top of the local image from "make setup". Needs no network.
FROM agentic-root-cause-evals-api-deps:local
WORKDIR /srv
COPY app/api/arc_api ./arc_api
USER 10001:10001
CMD ["uvicorn", "arc_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
