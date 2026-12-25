import { mountIsland } from '../shared/mount-island';
import { ManagementApp } from './ManagementApp';

const demoMode = document.getElementById('management-root')?.dataset.demoMode === 'true';
mountIsland('management-root', <ManagementApp demoMode={demoMode} />);
