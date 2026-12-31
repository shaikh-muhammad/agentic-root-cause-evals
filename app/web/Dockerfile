# Production build on top of the local images from "make setup".
FROM agentic-root-cause-evals-console-deps:local AS build
COPY app/web/next.config.ts app/web/tsconfig.json ./
COPY app/web/app ./app
RUN --network=none npm run build

FROM agentic-root-cause-evals-console-base:local
# The console never needs npm or Yarn, and they bring packages with known problems.
RUN --network=none rm -rf /usr/local/lib/node_modules /opt/yarn-* \
    /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
    /usr/local/bin/yarn /usr/local/bin/yarnpkg
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
ENV HOSTNAME=0.0.0.0 PORT=3000
USER node
CMD ["node", "server.js"]
