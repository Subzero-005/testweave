function isAdult(user) {
  return user.age >= 18;
}

function displayName(user) {
  return `${user.first} ${user.last}`.trim();
}

module.exports = { isAdult, displayName };
