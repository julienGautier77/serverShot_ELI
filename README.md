# serverShot_ELI

Serveur des numéros de tir ELI.

- Lit la carte NI (nidaqmx, Dev1/ctr0) et incrémente le numéro de tir à chaque trigger.
  Sans nidaqmx ou sans carte, le serveur tourne quand même : le bouton `Test Trig` simule un tir.
- Publie les événements en ZMQ (SHOOT, CONFIG, REGISTERED, HEARTBEAT, CAMERA play/stop)
  aux clients : visu (`WinOption.py`, Options > serveur) dans camera, hamamatsu2...
- Serveur TCP/IP pour LabVIEW.

## Lancement
    python serverShotELI.py

## Configuration (propre à la machine, pas dans git)
Copier `configTir.ini.example` en `configTir.ini` puis régler :
`pathMain` (dossier des données), `shootNumber`, et les ports
(`pub_port`, `sub_port`, `rep_port`, `tcpip_port`).

## Enregistrement local ou sur le serveur
Case `Local` (cochée par défaut, mémorisée dans `local` du `configTir.ini`) :
- cochée : chaque visu enregistre sur son propre ordi, dans le path réglé dans visu.
  Le serveur n'envoie pas de path (seulement le numéro de tir et l'autosave).
- décochée : le serveur envoie à chaque visu le dossier `pathMain/AAAA_MM_JJ/<nom visu>`
  (disque partagé accessible par tous les ordis).

## Dépendances
PyQt6, qdarkstyle, pyzmq, nidaqmx (optionnel)
