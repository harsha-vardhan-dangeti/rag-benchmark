// CloudFront Function (viewer request) for /api/*: FastAPI serves its routes at the root, so drop "/api".
function handler(event) {
  var request = event.request;
  request.uri = request.uri.replace(/^\/api(?=\/|$)/, '') || '/';
  return request;
}
