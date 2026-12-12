// Google Cast solo en Android: en iPhone se usa AirPlay y no se instala el
// SDK de Cast (react-native.config.js lo saca de iOS).
const { withAndroidGoogleCast } = require("react-native-google-cast/lib/commonjs/plugin/withAndroidGoogleCast");

// CC1AD845 = receptor por defecto de Google (gratis, sin registrar app).
// Version fija: la 23.x trae mediarouter 1.9, que exige compileSdk 37 y Android Gradle 9.1.
module.exports = (config) =>
  withAndroidGoogleCast(config, { receiverAppId: "CC1AD845", expandedController: false, androidPlayServicesCastFrameworkVersion: "22.3.1" });
