FROM python:3.13-slim AS evaluator
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /src
COPY requirements-pdf.txt ./
RUN python -m pip install --no-cache-dir -r requirements-pdf.txt
COPY rules/ ./rules/
COPY wapsi/ ./wapsi/
COPY tests/ ./tests/
RUN python -m unittest discover -s tests && python -m wapsi.evaluate --out /generated

FROM node:24-bookworm-slim AS build
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app/dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY dashboard/ ./
COPY --from=evaluator /generated/ /app/evals/
RUN npm test && npm run build

FROM node:24-bookworm-slim AS runtime
ENV WAPSI_DATASET=/app/evals/dashboard.json NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production
WORKDIR /app/dashboard
COPY --chown=node:node --from=build /app/dashboard/package.json /app/dashboard/package-lock.json ./
COPY --chown=node:node --from=build /app/dashboard/node_modules ./node_modules
COPY --chown=node:node --from=build /app/dashboard/.next ./.next
COPY --chown=node:node --from=evaluator /generated/ /app/evals/
USER node
EXPOSE 3000
CMD ["node", "node_modules/next/dist/bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
