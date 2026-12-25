# Production build on top of the local images from "make setup".
FROM agentic-root-cause-evals-console-deps:local AS build
COPY app/web/next.config.ts app/web/tsconfig.json ./
COPY app/web/app ./app
RUN --network=none npm run build

FROM agentic-root-cause-evals-console-base:local
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
ENV HOSTNAME=0.0.0.0 PORT=3000
USER node
CMD ["node", "server.js"]
