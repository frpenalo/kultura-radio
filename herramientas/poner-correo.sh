#!/bin/bash
# Guarda la clave del buzon de la radio para los avisos de anunciantes y manda un correo
# de prueba. La clave no se muestra en pantalla ni queda en historial.
CONF=/opt/subwave/secretos/correo.env
USUARIO=hola@kulturaradio.com
read -rp "Correo donde quieres recibir los avisos: " AVISOS
[[ "$AVISOS" == *@*.* ]] || { echo "Ese correo no parece valido"; exit 1; }
read -rsp "Clave del buzon $USUARIO (no se ve al escribir): " CLAVE; echo
[ -n "$CLAVE" ] || { echo "La clave esta vacia"; exit 1; }
umask 077
printf 'CORREO_USUARIO=%s\nCORREO_CLAVE=%s\nCORREO_AVISOS=%s\n' "$USUARIO" "$CLAVE" "$AVISOS" > "$CONF"
if ERROR=$(python3 /opt/subwave/push/correo.py prueba 2>&1); then
  echo "Listo. Revisa tu correo (mira tambien en spam)."
else
  rm -f "$CONF"
  echo "No funciono y no se guardo nada: $(tail -1 <<< "$ERROR")"; exit 1
fi
