FROM python:3.13-slim AS build
WORKDIR /build
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ make \
    && rm -rf /var/lib/apt/lists/*
COPY Makefile *.cpp *.hpp ./
RUN make CXXFLAGS='-O2 -Wall -Wextra -Wpedantic -Werror'
COPY scripts/convert_game_logs.py scripts/prepare_demo_data.py scripts/
RUN python -m pip install --no-cache-dir pyarrow==26.0.1 \
    && python -B scripts/prepare_demo_data.py /build/seasons \
    && chmod 0444 /build/seasons/*.csv

FROM python:3.13-slim
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-web.txt ./
RUN python -m pip install --no-cache-dir -r requirements-web.txt
COPY --from=build /build/NBADatabase /app/NBADatabase
COPY --from=build /build/seasons /app/seasons
COPY scripts/ask_nbadb.py scripts/nbadb_query.py scripts/nbadb_web.py scripts/
COPY web/ web/
ENV NBADB_DATA_DIR=/app/seasons PORT=10000 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
RUN PYTHONPATH=/app/scripts python -B -c 'from nbadb_web import create_app; assert create_app().test_client().get("/api/health").status_code == 200'
EXPOSE 10000
CMD ["python", "-B", "scripts/nbadb_web.py", "--host", "0.0.0.0"]
