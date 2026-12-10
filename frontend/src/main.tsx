import ReactDOM from 'react-dom'
import './index.css'
import App from './App.tsx'

// Extensiones del navegador mueven nodos y React 18 revienta con removeChild.
// Sin esto el contenedor de la app se vacía y el guardado no alcanza a salir.
const removeChildOriginal = Node.prototype.removeChild
Node.prototype.removeChild = function <T extends Node>(this: Node, child: T): T {
  if (child.parentNode !== this) return child
  return removeChildOriginal.call(this, child) as T
}

const insertBeforeOriginal = Node.prototype.insertBefore
Node.prototype.insertBefore = function <T extends Node>(
  this: Node,
  newNode: T,
  referenceNode: Node | null,
): T {
  if (referenceNode && referenceNode.parentNode !== this) return newNode
  return insertBeforeOriginal.call(this, newNode, referenceNode) as T
}

ReactDOM.render(
  <App />,
  document.getElementById('root')
)
