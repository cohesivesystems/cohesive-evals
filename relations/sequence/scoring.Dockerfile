FROM mcr.microsoft.com/dotnet/sdk@sha256:127d7d4d601ae26b8e04c54efb37e9ce8766931bded0ee59fcd799afd21d6850

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 \
    && apt-get clean
