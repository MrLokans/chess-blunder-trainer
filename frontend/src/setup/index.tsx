import { mountIsland } from '../shared/mount-island';
import { ALL_STORAGE_KEYS } from '../shared/storage-keys';
import { SetupApp } from './SetupApp';

for (const key of ALL_STORAGE_KEYS) {
  localStorage.removeItem(key);
}

mountIsland('setup-root', <SetupApp />);
