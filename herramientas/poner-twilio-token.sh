#!/bin/bash
# Guarda el Auth Token PRINCIPAL de Twilio (solo para verificar la firma de
# los avisos que manda Twilio). No se muestra en pantalla ni queda en historial.
set -e
ENV=/opt/subwave/.env
read -sp "Auth Token de Twilio (32 caracteres, no se ve al escribir): " TOK; echo
[ ${#TOK} -eq 32 ] || { echo "Debe tener 32 caracteres; revisa que copiaste el Auth Token"; exit 1; }
cp "$ENV" "$ENV.bak-authtoken"
grep -v "^TWILIO_AUTH_TOKEN=" "$ENV.bak-authtoken" > "$ENV"
echo "TWILIO_AUTH_TOKEN=$TOK" >> "$ENV"
chmod 600 "$ENV"; rm -f "$ENV.bak-authtoken"
echo "Listo: Auth Token guardado. Avisale a Claude."
