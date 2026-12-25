import { mountIsland } from '../shared/mount-island';
import { ImportApp } from './ImportApp';

const demoMode = document.getElementById('import-root')?.dataset.demoMode === 'true';
mountIsland('import-root', <ImportApp demoMode={demoMode} />);
