# syntax=docker/dockerfile:1

# Builds the Linux/amd64 executable of the LocalAI CN Sources add-on.
#
# The add-on imports only LocalAI's official add-on SDK (idle/protocol), but
# LocalAI's module path has no /v5 suffix while its tags are v5.x, so a plain
# `require github.com/mudler/LocalAI v5.2.0` is not a valid Go module version.
# The build therefore takes a LocalAI source tree as a named build context and
# points a container-local replace at it. Nothing about that replace is written
# back to the repository's go.mod.
#
# Usage (from the repository root):
#   docker build --build-context localai=/path/to/LocalAI \
#     -f addons/cn-sources/Dockerfile \
#     --output type=local,dest=addons/cn-sources/dist \
#     addons/cn-sources

FROM golang:1.26 AS build
ARG GOPROXY=https://goproxy.cn,direct
ENV GOPROXY=${GOPROXY} CGO_ENABLED=0 GOOS=linux GOARCH=amd64

WORKDIR /src
COPY go.mod go.sum ./
RUN --mount=type=bind,from=localai,target=/localai,readonly \
    go mod edit -replace github.com/mudler/LocalAI=/localai && \
    go mod download

COPY main.go ./
RUN --mount=type=bind,from=localai,target=/localai,readonly \
    go build -trimpath -ldflags="-s -w" -o /out/cn-sources .

FROM scratch
COPY --from=build /out/cn-sources /cn-sources
