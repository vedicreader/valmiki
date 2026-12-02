// Let the shell reach a plain-http server on a VPN address: Android cleartext and iOS ATS.
import fs from 'node:fs';
const edit = (p, f) => fs.existsSync(p) && fs.writeFileSync(p, f(fs.readFileSync(p, 'utf8')));
edit('android/app/src/main/AndroidManifest.xml', s => s.includes('usesCleartextTraffic') ? s : s.replace('<application', '<application android:usesCleartextTraffic="true"'));
edit('ios/App/App/Info.plist', s => s.includes('NSAppTransportSecurity') ? s : s.replace('<dict>', '<dict>\n\t<key>NSAppTransportSecurity</key>\n\t<dict><key>NSAllowsArbitraryLoads</key><true/></dict>\n\t<key>NSMicrophoneUsageDescription</key>\n\t<string>Dictate messages to your bots.</string>\n\t<key>NSCameraUsageDescription</key>\n\t<string>Send pictures to your bots.</string>'));
console.log('patched native projects for VPN http and camera/mic');
