import { store } from './store.js';
import { renderHome } from './components/home.js';
import { renderWorkspace } from './components/workspace.js';

const app = document.getElementById('app');

function render(state) {
  if (state.view === 'home') {
    renderHome(app, state);
  } else {
    renderWorkspace(app, state);
  }
}

store.subscribe(render);
render(store.get());
