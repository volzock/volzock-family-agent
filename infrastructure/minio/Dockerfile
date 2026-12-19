FROM golang:1.25-bookworm AS build
ARG REVISION=9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a
WORKDIR /src
RUN curl -fsSL --retry 3 "https://codeload.github.com/minio/minio/tar.gz/${REVISION}" | tar xz --strip-components=1
RUN go mod download && CGO_ENABLED=0 go build -trimpath -o /bin/minio .

FROM debian:bookworm-slim
COPY --from=build /bin/minio /usr/local/bin/minio
RUN mkdir /objects && chown 10001 /objects
ENV HOME=/tmp
USER 10001
ENTRYPOINT ["minio"]
