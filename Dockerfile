# syntax=docker/dockerfile:1.7
# One image, two handlers: the Lambda's image_config.command picks
# trawl.runtime.aws.plan_handler or trawl.runtime.aws.work_handler.
FROM ghcr.io/astral-sh/uv:0.5 AS uv

FROM public.ecr.aws/lambda/python:3.12 AS build
COPY --from=uv /uv /usr/local/bin/uv
RUN dnf install -y git && dnf clean all
WORKDIR /src
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# strata is a private git dependency: pass a read token as a build secret.
RUN --mount=type=secret,id=github_token \
    if [ -f /run/secrets/github_token ]; then \
      git config --global url."https://x-access-token:$(cat /run/secrets/github_token)@github.com/".insteadOf "https://github.com/"; \
    fi && \
    uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt && \
    uv pip install --system --target /opt/deps -r requirements.txt && \
    uv pip install --system --target /opt/deps --no-deps .

FROM public.ecr.aws/lambda/python:3.12
COPY --from=build /opt/deps ${LAMBDA_TASK_ROOT}
COPY trawl.example.yaml ${LAMBDA_TASK_ROOT}/trawl.yaml
ENV TRAWL_CONFIG=${LAMBDA_TASK_ROOT}/trawl.yaml
CMD ["trawl.runtime.aws.work_handler"]
