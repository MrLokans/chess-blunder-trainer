import { mountIsland } from '../shared/mount-island';
import { ProfilesApp } from './ProfilesApp';

const demoMode = document.getElementById('profiles-root')?.dataset.demoMode === 'true';
mountIsland('profiles-root', <ProfilesApp demoMode={demoMode} />);
