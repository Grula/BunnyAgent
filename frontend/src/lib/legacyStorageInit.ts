// Imported first in main.tsx: modules read localStorage while they load (the theme does),
// so the keys saved when the app was CrabAgent are carried over before any other import runs.
import { adoptLegacyStorage } from "./legacyStorage";

adoptLegacyStorage();
