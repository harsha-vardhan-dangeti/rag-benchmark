// CloudFront Function (viewer request) for the site bucket.
// The web app is a single-page app built as app.html; its routes are served that file. Paths without a file
// extension that are not app routes get the landing page. Everything else (assets) passes through.
var APP_ROUTES = ['/projects', '/settings', '/login'];

function handler(event) {
  var request = event.request;
  var uri = request.uri;
  for (var i = 0; i < APP_ROUTES.length; i++) {
    var route = APP_ROUTES[i];
    if (uri === route || uri.indexOf(route + '/') === 0) {
      request.uri = '/app.html';
      return request;
    }
  }
  if (uri.indexOf('.') === -1) request.uri = '/index.html';
  return request;
}
