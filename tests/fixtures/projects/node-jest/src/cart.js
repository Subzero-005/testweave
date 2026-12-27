function subtotal(items) {
  return items.reduce((sum, item) => sum + item.price * item.quantity, 0);
}

function applyDiscount(amount, percent) {
  if (percent < 0 || percent > 100) {
    throw new RangeError("percent must be between 0 and 100");
  }
  return amount * (1 - percent / 100);
}

function total(items, discount = 0) {
  return Math.round(applyDiscount(subtotal(items), discount) * 100) / 100;
}

module.exports = { subtotal, applyDiscount, total };
