#!/usr/bin/env python3
"""A stand-in for BlueZ on a private D-Bus bus, with one made-up Tigo CCA.

    dbus-daemon --session --fork --print-address   # then, with that address:
    DBUS_SESSION_BUS_ADDRESS=... python3 mock_bluez.py

The CCA advertises once discovery starts, accepts a connection, and serves
the Tigo GATT service: requests are [reqNum] "cmd=X[ params]" '\\0' written to
one characteristic, replies come back as notifications on another, each with
a 3-byte header and the body split into 20-byte pieces ending with '\\0'.
Protected commands need sid = SHA-512 hex of (uts + 159260), as on a real CCA.
Everything here is invented; nothing belongs to a real installation.
"""
import os
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_cca import CCA_MAC, UUID, parse_request, pieces, replies  # noqa: E402  (the CCA's side, shared)

ADAPTER = '/org/bluez/hci0'
OTHER_MAC = 'AA:BB:CC:00:11:22'
PROPS = 'org.freedesktop.DBus.Properties'

log = []  # requests the CCA received, for the test to check


class Obj(dbus.service.Object):
    def __init__(self, bus, path, iface, props):
        super().__init__(bus, path)
        self.path, self.iface, self.props = path, iface, props

    @dbus.service.method(PROPS, in_signature='ss', out_signature='v')
    def Get(self, iface, name):
        return self.props[name]

    @dbus.service.method(PROPS, in_signature='ssv')
    def Set(self, iface, name, value):
        self.props[name] = value

    @dbus.service.signal(PROPS, signature='sa{sv}as')
    def PropertiesChanged(self, iface, changed, invalidated):
        pass


class Root(dbus.service.Object):
    def __init__(self, bus):
        super().__init__(bus, '/')
        self.objs = {}
        self.discovering = False
        self.advertise = lambda: None

    def add(self, obj):
        self.objs[obj.path] = obj

    @dbus.service.method('org.freedesktop.DBus.ObjectManager', out_signature='a{oa{sa{sv}}}')
    def GetManagedObjects(self):
        if self.discovering:  # devices keep advertising, so BlueZ keeps (re)adding them
            self.advertise()
        return {dbus.ObjectPath(p): {o.iface: o.props} for p, o in self.objs.items()}


def main():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    name = dbus.service.BusName('org.bluez', bus)  # noqa: F841 (held for the bus name)
    root = Root(bus)

    class Adapter(Obj):
        @dbus.service.method('org.bluez.Adapter1', in_signature='a{sv}')
        def SetDiscoveryFilter(self, f):
            log.append('filter:' + str(f.get('Transport')))

        @dbus.service.method('org.bluez.Adapter1')
        def StartDiscovery(self):
            root.discovering = True
            root.advertise = advertise
            advertise()

        @dbus.service.method('org.bluez.Adapter1')
        def StopDiscovery(self):
            root.discovering = False

    def advertise():
        for mac, nm, rssi in ((CCA_MAC, 'Tigo CCA', -61), (OTHER_MAC, 'Speaker', -40)):
            path = ADAPTER + '/dev_' + mac.replace(':', '_')
            if path in root.objs:
                root.objs[path].props['RSSI'] = dbus.Int16(rssi)
                continue
            root.add(Device(bus, path, 'org.bluez.Device1', {
                'Address': mac, 'Name': nm, 'RSSI': dbus.Int16(rssi),
                'Connected': False, 'ServicesResolved': False}))

    class Device(Obj):
        @dbus.service.method('org.bluez.Device1')
        def Connect(self):
            if self.props['Address'] != CCA_MAC:
                raise dbus.exceptions.DBusException('org.bluez.Error.Failed', 'not a CCA')
            if 'connect-timeout' not in log:  # the first try times out, as on a real Pi
                log.append('connect-timeout')
                raise dbus.exceptions.DBusException('org.bluez.Error.Failed', 'Connection timed out')
            log.append('connect')
            svc = self.path + '/service0010'
            if svc in root.objs:  # BlueZ keeps the GATT tree between connections
                self.props['Connected'] = True
                GLib.timeout_add(300, lambda: self.props.__setitem__('ServicesResolved', True))
                return
            root.add(Obj(bus, svc, 'org.bluez.GattService1', {'UUID': UUID, 'Device': dbus.ObjectPath(self.path)}))
            notify = Char(bus, svc + '/char0011', 'org.bluez.GattCharacteristic1',
                          {'UUID': '0000aaaa-0000-1000-8000-00805f9b34fb', 'Service': dbus.ObjectPath(svc),
                           'Flags': dbus.Array(['notify'], signature='s')})
            root.add(notify)
            root.add(Char(bus, svc + '/char0013', 'org.bluez.GattCharacteristic1',
                          {'UUID': '0000bbbb-0000-1000-8000-00805f9b34fb', 'Service': dbus.ObjectPath(svc),
                           'Flags': dbus.Array(['write'], signature='s')}, notify))
            self.props['Connected'] = True
            GLib.timeout_add(300, lambda: self.props.__setitem__('ServicesResolved', True))

        @dbus.service.method('org.bluez.Device1')
        def Disconnect(self):
            log.append('disconnect')
            self.props['Connected'] = False
            self.props['ServicesResolved'] = False
            # BlueZ forgets an unpaired device soon after it stops hearing it,
            # GATT tree included; a client calling it then gets UnknownMethod.
            # Forgetting at once makes every later command cope with that.
            def forget():
                for p in [p for p in root.objs if p == self.path or p.startswith(self.path + '/')]:
                    root.objs.pop(p).remove_from_connection()
                return False
            GLib.timeout_add(100, forget)

    class Char(Obj):
        def __init__(self, bus, path, iface, props, notify=None):
            super().__init__(bus, path, iface, props)
            self.notify = notify

        @dbus.service.method('org.bluez.GattCharacteristic1')
        def StartNotify(self):
            log.append('notify-on')

        @dbus.service.method('org.bluez.GattCharacteristic1')
        def StopNotify(self):
            log.append('notify-off')

        @dbus.service.method('org.bluez.GattCharacteristic1', in_signature='aya{sv}')
        def WriteValue(self, value, opts):
            assert opts.get('type') == 'request', opts
            req, cmd, params = parse_request(value)
            log.append(cmd)

            def send(chunks=pieces(req, replies(cmd, params))):
                if chunks:
                    self.notify.PropertiesChanged('org.bluez.GattCharacteristic1', {
                        'Value': dbus.Array(chunks.pop(0), signature='y')}, [])
                    return True
                return False
            # NETWORK_INFO answers a second late, as a slow CCA can: the daemon
            # stores each reply as it lands, so a reader may find device info
            # in and network info not yet. (One-shot: timeout_add's id and False.)
            delay = 1000 if cmd == 'NETWORK_INFO' else 0
            GLib.timeout_add(delay, lambda: GLib.timeout_add(20, send) and False)

    root.add(Adapter(bus, ADAPTER, 'org.bluez.Adapter1', {'Address': '00:00:5E:00:53:01', 'Powered': False}))

    class Control(dbus.service.Object):
        @dbus.service.method('test.Mock', out_signature='as')
        def Log(self):
            return log

        @dbus.service.method('test.Mock', out_signature='b')
        def Powered(self):
            return bool(root.objs[ADAPTER].props['Powered'])
    Control(bus, '/test')
    print('ready', flush=True)
    GLib.MainLoop().run()


if __name__ == '__main__':
    sys.exit(main())
