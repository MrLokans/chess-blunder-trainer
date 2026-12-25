import { mountIsland } from '../shared/mount-island';
import { SettingsApp } from './SettingsApp';

const init = window.__settingsInit;
if (init) {
  mountIsland('settings-root', <SettingsApp init={init} />);
} else {
  console.error('Settings page: missing __settingsInit data');
}
