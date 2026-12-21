FROM mcr.microsoft.com/dotnet/sdk:9.0 AS build

WORKDIR /src

COPY BasicWebServer.csproj ./
RUN dotnet restore

COPY . ./

RUN dotnet publish \
    BasicWebServer.csproj \
    -c Release \
    -o /app/publish \
    /p:UseAppHost=false


FROM mcr.microsoft.com/dotnet/runtime:9.0 AS final

WORKDIR /app

COPY --from=build /app/publish .

ENTRYPOINT ["dotnet", "BasicWebServer.dll"]