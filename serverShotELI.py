# -*- coding: utf-8 -*-
"""
Created on Thu Dec 15 15:23:22 2022

@author: LOA
Serveur des numéros de tir (ELI)
Lit la carte NI et ajoute +1 à chaque signal de trig.

- ZMQ  : PUB (SHOOT, CONFIG, REGISTERED, HEARTBEAT, CAMERA), SUB (REGISTER,
         UNREGISTER, CLIENT_HEARTBEAT), REP ('shot:')
- TCP/IP pour les clients non ZMQ (LabVIEW) : 'numberShoot?', 'idShoot?'

Case 'Local' (cochée par défaut) : chaque visu enregistre sur son propre ordi,
le serveur n'envoie pas de path (REGISTERED / CONFIG sans clé 'path') et visu
garde le sien. Décochée : le serveur envoie à chaque visu un dossier sous
pathMain (disque partagé).

Si nidaqmx (ou la carte) n'est pas disponible, le serveur tourne quand même :
le bouton 'Test Trig' simule un tir.
"""
# pip install pyzmq PyQt6 qdarkstyle
# pip install nidaqmx   (optionnel : carte NI)
from PyQt6 import QtCore
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QFont
from PyQt6.QtWidgets import (QApplication, QLineEdit, QFileDialog, QSpacerItem, QSizePolicy,
                             QWidget, QVBoxLayout, QPushButton, QHBoxLayout, QLabel, QSpinBox,
                             QCheckBox)
import pathlib
import socket as _socket
import queue
import time
import sys
import os
import traceback
import uuid
import qdarkstyle
import zmq

try:
    import nidaqmx  # https://github.com/ni/nidaqmx-python
    NIDAQ_AVAILABLE = True
except ImportError:
    nidaqmx = None
    NIDAQ_AVAILABLE = False


def local_ip():
    """IP de la machine sur le réseau (gethostbyname donne 127.0.1.1 sous Linux)"""
    s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))  # aucun paquet n'est envoyé
        return s.getsockname()[0]
    except OSError:
        return _socket.gethostbyname(_socket.gethostname())
    finally:
        s.close()


class SERVERGUI(QWidget):
    """
    Interface du serveur de numéros de tir
    """

    def __init__(self, parent=None):
        super(SERVERGUI, self).__init__(parent)

        self.p = pathlib.Path(__file__)
        pathini = str(self.p.parent / 'configTir.ini')
        self.confTir = QtCore.QSettings(pathini, QtCore.QSettings.Format.IniFormat)
        self.pub_port = int(self.confTir.value('TIR/pub_port', 5009))     # pour publier les événements
        self.sub_port = int(self.confTir.value('TIR/sub_port', 5010))     # pour écouter les clients
        self.rep_port = int(self.confTir.value('TIR/rep_port', 5008))     # pour répondre aux requêtes des clients
        self.tcpip_port = int(self.confTir.value('TIR/tcpip_port', 5007))  # pour dialoguer en TCPIP (LabVIEW)
        self.pathMain = str(self.confTir.value('TIR/pathMain', ''))
        # Local : chaque visu enregistre sur son ordi, le path n'est pas envoyé
        self.local = self.confTir.value('TIR/local', True, type=bool)
        self.shot_number = int(self.confTir.value('TIR/shootNumber', 1))  # numéro du tir en cours
        self.date_shot = time.strftime("%Y%m%d_%H%M%S")  # date du dernier tir

        self.setStyleSheet(qdarkstyle.load_stylesheet(qt_api='pyqt6'))
        self.IPAddr = local_ip()

        self.setup()
        self.setWindowTitle('Shot number Server')
        self.setWindowIcon(QIcon(str(self.p.parent / 'icons' / 'LOA.png')))

        # serveur ZMQ
        self.ser = ZMQSERVER(self)
        self.ser.start()

        # serveur TCP/IP
        self.serTCP = TCPIPServer(parent=self)
        self.serTCP.signalServerTCPIPThread.connect(self.UpdateListClientTCPIP)
        self.serTCP.start()

        # carte NI (pour recevoir le trigger)
        self.daq = NIDAQ(self)
        self.daq.TRIGSHOOT.connect(self.ChangeTrig)
        self.daq.STATUS.connect(self.daqStatus)
        self.daq.start()

        self.actionButton()

    def setup(self):
        vbox1 = QVBoxLayout()

        label = QLabel('Shoot Server')
        label.setStyleSheet("color: green; font-weight: bold;")
        label.setFont(QFont("Arial", 15))
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vbox1.addWidget(label)

        hbox = QHBoxLayout()
        self.buttonPathMain = QPushButton('Path : ')
        self.pathBoxMain = QLineEdit(self.pathMain)
        self.localBox = QCheckBox('Local')
        self.localBox.setChecked(self.local)
        self.localBox.setToolTip("Coché : chaque visu enregistre sur son ordi local "
                                 "(le path n'est pas envoyé aux clients)")
        hbox.addWidget(self.buttonPathMain)
        hbox.addWidget(self.pathBoxMain)
        hbox.addWidget(self.localBox)
        vbox1.addLayout(hbox)
        self.updatePathWidgets()

        hbox0 = QHBoxLayout()
        labelIP = QLabel(f'IP : {self.IPAddr}')
        labelPort = QLabel(f"Port PUB : {self.pub_port}   Port SUB : {self.sub_port}   "
                           f"Port REQ : {self.rep_port}   Port TCPIP : {self.tcpip_port}")
        labelIP.setStyleSheet("color: green; font-weight: bold;")
        labelPort.setStyleSheet("color: green; font-weight: bold;")
        hbox0.addWidget(labelIP)
        hbox0.addWidget(labelPort)
        vbox1.addLayout(hbox0)

        hbox2 = QHBoxLayout()
        labelNbShoot = QLabel('Actual Shot Number : ')
        labelNbShoot.setStyleSheet('color : red;')
        labelNbShoot.setFont(QFont("Arial", 24))
        self.nbShoot = QSpinBox()
        self.nbShoot.setFont(QFont("Arial", 26))
        self.nbShoot.setStyleSheet('color : red;')
        self.nbShoot.setMaximum(100000)
        self.nbShoot.setValue(self.shot_number)
        hbox2.addWidget(labelNbShoot)
        hbox2.addWidget(self.nbShoot)
        vbox1.addLayout(hbox2)

        hboxDaq = QHBoxLayout()
        self.labelDaq = QLabel('NI card : ...')
        hboxDaq.addWidget(self.labelDaq)
        vbox1.addLayout(hboxDaq)

        hbox_tcpip = QHBoxLayout()
        hbox_tcpip.addWidget(QLabel('Client list TCPIP connected : '))
        self.Qlabel_listClient = QLabel('Aucun client connecté')
        hbox_tcpip.addWidget(self.Qlabel_listClient)
        vbox1.addLayout(hbox_tcpip)

        # caméras (clients ZMQ)
        self.vCamBox = QVBoxLayout()
        HCamlayoutLabel = QHBoxLayout()
        labelcam = QLabel(' Camera connected :')
        labelcam.setStyleSheet('color : green;')
        HCamlayoutLabel.addWidget(labelcam)
        self.autoSave = QCheckBox('autoSave')
        HCamlayoutLabel.addWidget(self.autoSave)
        # Play / Stop : met en acquisition (ou arrête) les caméras cochées "select"
        self.playButton = QPushButton('▶ Play')
        self.playButton.setStyleSheet('background-color: green; color: white; font-weight: bold;')
        self.stopButton = QPushButton('■ Stop')
        self.stopButton.setStyleSheet('background-color: #d32f2f; color: white; font-weight: bold;')
        HCamlayoutLabel.addWidget(self.playButton)
        HCamlayoutLabel.addWidget(self.stopButton)
        self.vCamBox.addLayout(HCamlayoutLabel)
        vbox1.addSpacerItem(QSpacerItem(20, 50, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding))
        widgetCam = QWidget()
        widgetCam.setLayout(self.vCamBox)
        widgetCam.setStyleSheet("background-color: rgb(0,48,57)")
        vbox1.addWidget(widgetCam)

        vbox1.addSpacerItem(QSpacerItem(20, 50, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding))
        self.butt = QPushButton('Test Trig')
        vbox1.addWidget(self.butt)
        self.setLayout(vbox1)

    def actionButton(self):
        self.butt.clicked.connect(self.ChangeTrig)
        self.buttonPathMain.clicked.connect(self.PathButtonChanged)
        self.pathBoxMain.editingFinished.connect(self.pathBoxChanged)
        self.localBox.toggled.connect(self.localChanged)
        self.nbShoot.valueChanged.connect(self.nbShootChanged)
        self.autoSave.stateChanged.connect(self.autoSaveButtonChanged)
        self.playButton.clicked.connect(lambda: self.ser.publish_camera_command('play'))
        self.stopButton.clicked.connect(lambda: self.ser.publish_camera_command('stop'))

    def ChangeTrig(self, *args):
        """Un trig a eu lieu (carte NI ou bouton Test Trig) : +1 au numéro de tir"""
        print('receive new trig')
        self.date_shot = time.strftime("%Y%m%d_%H%M%S")
        self.nbShoot.setValue(self.nbShoot.value() + 1)  # -> nbShootChanged

    def nbShootChanged(self, value):
        """Numéro de tir modifié (trig ou à la main) : sauvegarde et publication"""
        self.shot_number = int(value)
        self.confTir.setValue('TIR/shootNumber', self.shot_number)
        self.ser.publish_shoot_event(self.shot_number)

    def daqStatus(self, ok, msg):
        self.labelDaq.setText(f'NI card : {msg}')
        self.labelDaq.setStyleSheet('color : green;' if ok else 'color : orange;')

    def PathButtonChanged(self):
        path = QFileDialog.getExistingDirectory(self, 'Data folder', self.pathMain)
        if path:
            self.pathBoxMain.setText(path)
            self.pathBoxChanged()

    def pathBoxChanged(self):
        path = self.pathBoxMain.text().strip()
        if path == self.pathMain:
            return
        self.pathMain = path
        self.confTir.setValue('TIR/pathMain', self.pathMain)
        if not self.local:
            self.ser.update_all_client_paths(base_path=self.pathMain)

    def localChanged(self, checked):
        """Local coché : plus de path envoyé. Décoché : path du serveur envoyé à tous"""
        self.local = checked
        self.confTir.setValue('TIR/local', self.local)
        self.updatePathWidgets()
        if not self.local:
            self.ser.update_all_client_paths(base_path=self.pathMain)

    def updatePathWidgets(self):
        """En mode local les paths du serveur ne servent pas : on les grise"""
        self.buttonPathMain.setEnabled(not self.local)
        self.pathBoxMain.setEnabled(not self.local)
        if hasattr(self, 'ser'):
            self.ser.set_client_path_enabled(not self.local)

    def autoSaveButtonChanged(self):
        self.ser.update_all_client_autosave(autosave=self.autoSave.isChecked())

    def UpdateListClientTCPIP(self, clientlist):
        print('number of client TCPIP connected : ', len(clientlist))
        if len(clientlist) == 0:
            text = "Aucun client connecté"
        else:
            text = f"Clients connectés ({len(clientlist)}):\n"
            for address in clientlist.values():
                text += f"  • {address[0]}:{address[1]}\n"
        self.Qlabel_listClient.setText(text)

    def closeEvent(self, event):
        """Fermeture de la fenêtre"""
        self.daq.stopThread()
        self.serTCP.stopThread()
        self.ser.stopThread()
        event.accept()


class ZMQSERVER(QtCore.QThread):
    '''
    Serveur ZMQ 100% événementiel
    - PUB socket : publie SHOOT, CONFIG, REGISTERED, HEARTBEAT, CAMERA
    - SUB socket : écoute REGISTER, UNREGISTER, CLIENT_HEARTBEAT des clients
    - REP socket : répond à 'shot:' par le numéro de tir

    Les sockets ZMQ ne sont pas thread-safe : tout envoi passe par une file
    (self._outbox) vidée par ce thread. Les widgets ne sont touchés que dans
    le thread de l'interface (via invokeMethod en QueuedConnection).
    '''

    def __init__(self, parent=None):
        super(ZMQSERVER, self).__init__(parent)
        self.parent = parent
        self.pub_port = self.parent.pub_port
        self.sub_port = self.parent.sub_port
        self.rep_port = self.parent.rep_port

        self.client_widget = {}  # client_id -> (label, checkbox, Hcam, pathBox, buttonPath)
        self.isRunning = True
        self._outbox = queue.Queue()

        # heartbeat envoyé aux clients
        self.heartbeat_interval = 5.0
        self.last_heartbeat = time.time()

        # heartbeat des clients
        self.client_last_seen = {}
        self.client_timeout = 30

        self.context = zmq.Context()

        self.pub_socket = self.context.socket(zmq.PUB)
        self.pub_socket.bind(f"tcp://*:{self.pub_port}")

        self.sub_socket = self.context.socket(zmq.SUB)
        self.sub_socket.bind(f"tcp://*:{self.sub_port}")
        for topic in ("REGISTER", "UNREGISTER", "CLIENT_HEARTBEAT"):
            self.sub_socket.setsockopt_string(zmq.SUBSCRIBE, topic)

        self.rep_socket = self.context.socket(zmq.REP)
        self.rep_socket.bind(f"tcp://*:{self.rep_port}")

        print(f'ZMQ PUB server ready on port {self.pub_port}')
        print(f'ZMQ SUB server ready on port {self.sub_port}')
        print(f'ZMQ REP server ready on port {self.rep_port}')

    def _send(self, topic, payload):
        """Mettre un message PUB en file (appelable depuis n'importe quel thread)"""
        self._outbox.put((topic, payload))

    def _flush_outbox(self):
        while True:
            try:
                topic, payload = self._outbox.get_nowait()
            except queue.Empty:
                return
            self.pub_socket.send_string(topic, zmq.SNDMORE)
            self.pub_socket.send_json(payload)

    def run(self):
        """Boucle principale"""
        print('Start listening (ZMQ)')
        poller = zmq.Poller()
        poller.register(self.sub_socket, zmq.POLLIN)
        poller.register(self.rep_socket, zmq.POLLIN)
        try:
            while self.isRunning:
                socks = dict(poller.poll(50))

                if socks.get(self.sub_socket) == zmq.POLLIN:
                    try:
                        topic = self.sub_socket.recv_string()
                        event = self.sub_socket.recv_json()
                        if topic == "REGISTER":
                            self._handle_client_register(event)
                        elif topic == "UNREGISTER":
                            self._handle_client_unregister(event)
                        elif topic == "CLIENT_HEARTBEAT":
                            self._handle_client_heartbeat(event)
                    except Exception as e:
                        print(f'Error processing client event: {e}')
                        traceback.print_exc()

                if socks.get(self.rep_socket) == zmq.POLLIN:
                    try:
                        request = self.rep_socket.recv_string()
                        print('request : ', request)
                        if request == 'shot:':
                            self.rep_socket.send_string(str(self.parent.shot_number))
                            print(f"Responded to shot request: # {self.parent.shot_number}")
                        else:
                            self.rep_socket.send_json({'error': 'Unknown request type'})
                    except Exception as e:
                        print(f'Error processing REP request: {e}')
                        traceback.print_exc()
                        try:  # répondre quand même pour ne pas bloquer le client
                            self.rep_socket.send_json({'error': str(e)})
                        except Exception:
                            pass

                now = time.time()
                if now - self.last_heartbeat >= self.heartbeat_interval:
                    self._send("HEARTBEAT", {"timestamp": now})
                    self.last_heartbeat = now

                self._check_client_timeouts(now)
                self._flush_outbox()

        except Exception as e:
            print(f'Exception in ZMQ server: {e}')
            traceback.print_exc()
        finally:
            for s in (self.sub_socket, self.pub_socket, self.rep_socket):
                s.close(linger=0)
            self.context.term()

    def _handle_client_heartbeat(self, event):
        client_id = event.get('client_id')
        if client_id:
            self.client_last_seen[client_id] = time.time()

    def _check_client_timeouts(self, current_time):
        """Supprimer les clients qui n'ont plus envoyé de heartbeat"""
        for client_id, last_seen in list(self.client_last_seen.items()):
            if current_time - last_seen > self.client_timeout:
                self.client_last_seen.pop(client_id, None)
                print('client déconnecté (timeout)', client_id)
                self._invoke('_remove_client_ui', client_id)

    def _invoke(self, method, *args):
        """Appeler une méthode de ce QObject dans le thread de l'interface"""
        QtCore.QMetaObject.invokeMethod(
            self, method, QtCore.Qt.ConnectionType.QueuedConnection,
            *[QtCore.Q_ARG(str, a) for a in args])

    def _handle_client_register(self, event):
        client_id = event.get('client_id')
        if not client_id:
            return
        name_visu = event.get('name', 'Unknown')
        print(f'New client registering: {name_visu} ({client_id})')
        self.client_last_seen[client_id] = time.time()
        # l'UI est créée dans le thread GUI, qui envoie ensuite la confirmation
        self._invoke('_create_client_ui', client_id, name_visu)

    def _handle_client_unregister(self, event):
        client_id = event.get('client_id')
        print(f"Client unregistering: {event.get('name', 'Unknown')} ({client_id})")
        self.client_last_seen.pop(client_id, None)
        if client_id:
            self._invoke('_remove_client_ui', client_id)

    def _send_registration_confirmation(self, client_id):
        """Confirmation d'enregistrement avec la config initiale (thread GUI)"""
        if client_id not in self.client_widget:
            return
        label, checkbox, Hcam, pathBox, buttonPath = self.client_widget[client_id]
        event = {
            'client_id': client_id,
            'status': 'ok',
            'autosave': checkbox.isChecked() and self.parent.autoSave.isChecked()
        }
        if not self.parent.local:  # en local visu garde son propre path
            event['path'] = pathBox.text()
        self._send("REGISTERED", event)
        print(f"Sent registration confirmation to {client_id}")
        self.publish_shoot_event(self.parent.shot_number)  # maj tir actuel

    def _client_folder(self, base_path, name_visu):
        folder = os.path.join(base_path, time.strftime("%Y_%m_%d"), name_visu)
        if self.parent.local:  # dossier non utilisé : on ne le crée pas
            return folder
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            print(f'Cannot create folder {folder}: {e}')
        return folder

    @QtCore.pyqtSlot(str, str)
    def _create_client_ui(self, client_id, name_visu):
        """Créer l'interface du client (thread GUI)"""
        if client_id not in self.client_widget:  # un client peut se ré-enregistrer
            Hcam = QHBoxLayout()
            label = QLabel(name_visu)
            label.setStyleSheet("background-color : green;")
            pathBox = QLineEdit(self._client_folder(self.parent.pathMain, name_visu))
            buttonPath = QPushButton('Path : ')
            buttonPath.clicked.connect(lambda: self.path_changed(pathBox, client_id))
            pathBox.setEnabled(not self.parent.local)
            buttonPath.setEnabled(not self.parent.local)
            checkbox = QCheckBox('select')
            checkbox.setChecked(True)
            self.client_widget[client_id] = (label, checkbox, Hcam, pathBox, buttonPath)
            Hcam.addWidget(label)
            Hcam.addWidget(buttonPath)
            Hcam.addWidget(pathBox)
            Hcam.addWidget(checkbox)
            self.parent.vCamBox.addLayout(Hcam)
        self._send_registration_confirmation(client_id)

    @QtCore.pyqtSlot(str)
    def _remove_client_ui(self, client_id):
        """Supprimer l'interface du client (thread GUI)"""
        if client_id in self.client_widget:
            label, checkbox, Hcam, pathBox, buttonPath = self.client_widget.pop(client_id)
            for w in (label, checkbox, pathBox, buttonPath):
                w.deleteLater()
            self.parent.vCamBox.removeItem(Hcam)
            Hcam.deleteLater()

    def path_changed(self, pathBox, client_id):
        """Changement de path d'un client"""
        path = QFileDialog.getExistingDirectory(self.parent, 'Client folder', pathBox.text())
        if path:
            pathBox.setText(path)
            if not self.parent.local:
                self.publish_config_update(client_id, path=path)

    def set_client_path_enabled(self, enabled):
        """Griser (mode local) ou non les paths des clients (thread GUI)"""
        for label, checkbox, Hcam, pathBox, buttonPath in self.client_widget.values():
            pathBox.setEnabled(enabled)
            buttonPath.setEnabled(enabled)

    def update_all_client_paths(self, base_path=None):
        """Le path principal a changé : nouveau path pour chaque client"""
        for client_id, (label, checkbox, Hcam, pathBox, buttonPath) in list(self.client_widget.items()):
            new_path = self._client_folder(base_path, label.text())
            pathBox.setText(new_path)
            self.publish_config_update(client_id, path=new_path)
        print(f"Updated all client paths based on: {base_path}")

    def update_all_client_autosave(self, autosave=False):
        for client_id, (label, checkbox, Hcam, pathBox, buttonPath) in list(self.client_widget.items()):
            if checkbox.isChecked():
                self.publish_config_update(client_id, autosave=autosave)

    def publish_shoot_event(self, shoot_number):
        """Publier un événement de tir"""
        self._send("SHOOT", {
            'number': shoot_number,
            'timestamp': time.strftime("%Y%m%d_%H%M%S")
        })
        print(f"📡 Published SHOOT event: #{shoot_number}")

    def publish_config_update(self, client_id=None, path=None, autosave=None):
        """
        Publier une mise à jour de configuration (path/autosave)
        Si client_id est None, s'adresse à tous les clients
        """
        event = {'timestamp': time.time()}
        if client_id:
            event['client_id'] = client_id
        if path is not None:
            event['path'] = path
        if autosave is not None:
            event['autosave'] = autosave
        self._send("CONFIG", event)
        print(f"Published CONFIG update: {event}")

    def publish_camera_command(self, action):
        """
        Publier un ordre caméra ('play' ou 'stop') sur le topic CAMERA à chaque
        client coché "select". Les anciens clients ne sont pas abonnés à CAMERA.
        """
        for client_id, (label, checkbox, Hcam, pathBox, buttonPath) in list(self.client_widget.items()):
            if checkbox.isChecked():
                self._send("CAMERA", {
                    'client_id': client_id,
                    'action': action,
                    'timestamp': time.time()
                })
                print(f"Published CAMERA {action} to {label.text()}")

    def stopThread(self):
        print('Closing ZMQ server')
        self.isRunning = False
        self.wait(2000)
        print('ZMQ server stopped')


class NIDAQ(QtCore.QThread):
    """Compte les fronts descendants sur Dev1/ctr0 et émet TRIGSHOOT à chaque trig"""
    TRIGSHOOT = QtCore.pyqtSignal(int)
    STATUS = QtCore.pyqtSignal(bool, str)

    def __init__(self, parent=None, channel="Dev1/ctr0"):
        super(NIDAQ, self).__init__(parent)
        self.parent = parent
        self.channel = channel
        self.stop = False

    def run(self):
        if not NIDAQ_AVAILABLE:
            print('nidaqmx not installed : no NI card, use Test Trig')
            self.STATUS.emit(False, 'nidaqmx not installed (simulation : use Test Trig)')
            return
        try:
            with nidaqmx.Task() as task:
                task.ci_channels.add_ci_count_edges_chan(self.channel, edge=nidaqmx.constants.Edge.FALLING)
                task.start()
                self.STATUS.emit(True, f'{self.channel} ready')
                a = task.read()
                while not self.stop:
                    time.sleep(0.01)
                    b = task.read()
                    if b != a:
                        a = b
                        self.TRIGSHOOT.emit(a)
        except Exception as e:
            print(f'NI card error : {e}')
            self.STATUS.emit(False, f'error {self.channel} : {e} (use Test Trig)')

    def stopThread(self):
        self.stop = True
        self.wait(1000)


###### 2ème serveur en TCPIP pour les clients non ZMQ (ex LabVIEW)

class TCPIPServer(QtCore.QThread):
    '''Serveur TCP/IP multi-clients'''
    signalServerTCPIPThread = QtCore.pyqtSignal(object)

    def __init__(self, parent=None):
        super(TCPIPServer, self).__init__(parent)
        self.parent = parent
        self.serverPort = self.parent.tcpip_port
        self.clientList = dict()
        self.listClient = []
        self.serversocket = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        self.serversocket.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
        try:
            self.serversocket.bind(('', self.serverPort))  # toutes les interfaces
            self.serversocket.listen(20)
            self.isConnected = True
            print('server shot TCPIP ready on port', self.serverPort)
        except OSError as e:
            print('error connection server TCPIP', e)
            self.isConnected = False

    def run(self):
        try:
            while self.isConnected:
                client_socket, client_adress = self.serversocket.accept()
                print('new client connected TCPIP from ', client_adress)
                client_thread = CLIENTTHREAD(client_socket, client_adress, parent=self)
                client_thread.signalClientThread_TCPIP.connect(self.signalFromClient)
                self.listClient.append(client_thread)
                client_thread.start()
        except OSError as e:
            if self.isConnected:
                print('exception server TCPIP', e)

    def signalFromClient(self, sig):
        client_id, client_adresse = sig[0], sig[1]
        if client_adresse == 0:  # client déconnecté
            self.clientList.pop(client_id, None)
            self.listClient = [c for c in self.listClient if c.client_id != client_id]
            print(f'Client TCPIP {client_id} removed')
        else:
            self.clientList[client_id] = client_adresse
            print(f'Client TCPIP {client_id} added from {client_adresse}')
        self.signalServerTCPIPThread.emit(self.clientList.copy())

    def stopThread(self):
        print('closing server TCPIP')
        self.isConnected = False
        for client in self.listClient:
            client.stopThread()
        try:
            self.serversocket.shutdown(_socket.SHUT_RDWR)
        except OSError:
            pass
        self.serversocket.close()
        self.wait(1000)
        print('stop server TCPIP')


class CLIENTTHREAD(QtCore.QThread):
    '''Un client TCP/IP'''
    signalClientThread_TCPIP = QtCore.pyqtSignal(object)

    def __init__(self, client_socket, client_adresse, parent=None):
        super(CLIENTTHREAD, self).__init__()
        self.client_socket = client_socket
        self.client_adresse = client_adresse
        self.parent = parent
        self.client_id = str(uuid.uuid4())
        self.stop = False

    def run(self):
        self.signalClientThread_TCPIP.emit([self.client_id, self.client_adresse, None])
        gui = self.parent.parent
        try:
            while not self.stop:
                data = self.client_socket.recv(1024)
                msgReceived = data.decode(errors='replace').strip()
                if not data:
                    break  # client déconnecté
                try:
                    if msgReceived == 'numberShoot?':
                        self.client_socket.sendall(str(gui.shot_number).encode())
                    elif msgReceived == 'idShoot?':
                        self.client_socket.sendall(f"{gui.shot_number}@{gui.date_shot}".encode())
                except Exception:
                    traceback.print_exc()
                    self.client_socket.sendall(b'error')
        except OSError as e:
            if not self.stop:
                print('client TCPIP deconnection', e)
        finally:
            self.client_socket.close()
            self.signalClientThread_TCPIP.emit([self.client_id, 0, 0])

    def stopThread(self):
        self.stop = True
        try:
            self.client_socket.shutdown(_socket.SHUT_RDWR)
        except OSError:
            pass
        self.wait(500)


if __name__ == '__main__':
    appli = QApplication(sys.argv)
    e = SERVERGUI()
    e.show()
    sys.exit(appli.exec())
