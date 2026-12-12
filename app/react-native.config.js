// Google Cast solo en Android (en iPhone, AirPlay): sin pod de Cast en iOS.
module.exports = {
  dependencies: {
    "react-native-google-cast": { platforms: { ios: null } },
  },
};
