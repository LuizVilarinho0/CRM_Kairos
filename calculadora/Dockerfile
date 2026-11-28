# Calculadora de Tributos da Receita Federal (CBS, IBS e IS — regime regular), para o módulo fiscal do Kairos.
# Código oficial (licença MIT): https://github.com/ReceitaFederal/calculadora-rtc-regime-regular
#
# VERSÃO FIXADA: tag 1.6.1 (commit 150cccbe). Para atualizar, troque as duas linhas abaixo, teste com
# api/testes/teste_fiscal.py (CALCULADORA_REAL=...) e confira os casos do contador.
# Rode como serviço PRIVADO (nunca exposto à internet): a calculadora não tem login.
ARG CALC_TAG=1.6.1
ARG CALC_COMMIT=150cccbe414d4a5edea703e4f7a424af5aa222c7

FROM eclipse-temurin:21-jdk AS build
ARG CALC_TAG
ARG CALC_COMMIT
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone --depth 1 --branch "${CALC_TAG}" https://github.com/ReceitaFederal/calculadora-rtc-regime-regular.git . \
 && test "$(git rev-parse HEAD)" = "${CALC_COMMIT}"
# banco de dados das tabelas oficiais (SQLite, somente leitura) e o programa
RUN mkdir -p calculadora/db \
 && ./mvnw -q flyway:migrate -Dflyway.configFiles=./flyway/flyway-pro.conf --batch-mode --errors \
 && ./mvnw -q clean package -DskipTests --batch-mode

FROM eclipse-temurin:21-jre
ENV TZ=America/Sao_Paulo
WORKDIR /app
COPY --from=build /src/target/api-regime-geral.jar ./api-regime-geral.jar
COPY --from=build /src/calculadora/db/calculadora-pro.db ./calculadora/db/calculadora-pro.db
RUN useradd --system --no-create-home calc && chown -R calc /app
USER calc
EXPOSE 8080
# memória: cabe num serviço de 512 MB (medido: ~420 MB com -Xmx300m)
ENV JAVA_OPTS="-Xmx300m -XX:+UseSerialGC -XX:MaxMetaspaceSize=160m"
CMD ["sh", "-c", "exec java $JAVA_OPTS -Dspring.profiles.active=offline -Dserver.port=${PORT:-8080} -jar api-regime-geral.jar"]
