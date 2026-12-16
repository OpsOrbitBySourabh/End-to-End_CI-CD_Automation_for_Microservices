const money = value => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(value);
const cart = new Map();
let products = [];

async function loadProducts() {
  const grid = document.querySelector('#product-grid');
  try {
    const response = await fetch('/api/catalog/products');
    if (!response.ok) throw new Error('Could not load products');
    products = await response.json();
    grid.innerHTML = products.map(product => `
      <article class="product-card"><div class="product-art art-${product.id % 4}"><span>${escapeHtml(product.image)}</span><small>${escapeHtml(product.category)}</small></div>
      <div class="product-info"><div><h3>${escapeHtml(product.name)}</h3><p>${escapeHtml(product.description)}</p></div><strong>${money(product.price)}</strong></div>
      <button class="add-button" data-id="${product.id}" ${product.in_stock ? '' : 'disabled'}>${product.in_stock ? 'Add to bag　＋' : 'Sold out'}</button></article>`).join('');
    grid.querySelectorAll('.add-button').forEach(button => button.addEventListener('click', () => addToCart(Number(button.dataset.id))));
  } catch {
    grid.innerHTML = '<p class="error">We could not reach the collection. Please refresh in a moment.</p>';
  }
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
}

function addToCart(id) {
  cart.set(id, (cart.get(id) || 0) + 1);
  renderCart();
  const toast = document.querySelector('#toast');
  toast.textContent = 'Added to your bag'; toast.classList.add('visible');
  setTimeout(() => toast.classList.remove('visible'), 1500);
}

function renderCart() {
  const count = [...cart.values()].reduce((sum, quantity) => sum + quantity, 0);
  document.querySelector('#cart-count').textContent = count;
  const items = [...cart.entries()].map(([id, quantity]) => {
    const product = products.find(item => item.id === id);
    return product ? `<div class="bag-item"><span class="bag-icon">${escapeHtml(product.image)}</span><div><strong>${escapeHtml(product.name)}</strong><small>${money(product.price)} × ${quantity}</small></div><strong>${money(product.price * quantity)}</strong><button class="remove-item" data-id="${id}" aria-label="Remove ${escapeHtml(product.name)}">−</button></div>` : '';
  }).join('');
  document.querySelector('#cart-items').innerHTML = items || '<p class="empty-bag">Your bag is waiting for something good.</p>';
  document.querySelectorAll('.remove-item').forEach(button => button.addEventListener('click', () => {
    const id = Number(button.dataset.id); const quantity = cart.get(id) || 0;
    if (quantity <= 1) cart.delete(id); else cart.set(id, quantity - 1);
    renderCart();
  }));
  const total = [...cart.entries()].reduce((sum, [id, quantity]) => sum + (products.find(p => p.id === id)?.price || 0) * quantity, 0);
  document.querySelector('#cart-total').textContent = money(total);
}

document.querySelector('#cart-toggle').addEventListener('click', () => document.querySelector('#cart-dialog').showModal());
document.querySelector('#close-cart').addEventListener('click', () => document.querySelector('#cart-dialog').close());
document.querySelector('#checkout-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (!cart.size) return;
  const form = new FormData(event.currentTarget);
  const payload = { customer_name: form.get('customer_name'), customer_email: form.get('customer_email'), items: [...cart].map(([product_id, quantity]) => ({ product_id, quantity })) };
  const button = event.currentTarget.querySelector('button'); button.disabled = true; button.textContent = 'Placing order…';
  const message = document.querySelector('#checkout-message');
  try {
    const response = await fetch('/api/orders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Order could not be placed');
    message.textContent = `Thank you. Order #${result.id} is confirmed.`; message.className = 'success-message';
    cart.clear(); renderCart(); event.currentTarget.reset();
  } catch (error) { message.textContent = error.message; message.className = 'error-message'; }
  finally { button.disabled = false; button.innerHTML = 'Place order <span>↗</span>'; }
});

loadProducts();
