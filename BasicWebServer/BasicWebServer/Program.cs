// See https://aka.ms/new-console-template for more information
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using StackExchange.Redis;
using System.Web;

class Program
{
    public static class SystemState
    {
        public static bool CacheHealthy { get; set; } = true;
    }
    static async Task Main()
    {
        int port = 
            int.TryParse(
            Environment.GetEnvironmentVariable("PORT"),
            out int cloudRunPort
            )
            ? cloudRunPort
            : 8080;
        var listener = new TcpListener(IPAddress.Any, port);

        

        var router = new Router();
        var store = new UrlStore();

        router.Register("GET", "/hello", (req) =>
        {
            string name = req.Query.ContainsKey("name") ? req.Query["name"] : "world";

            return new HttpResponse
            {
                Body = $"Hello, {name}"
            };
        });

        router.Register("POST", "/hello", (req) =>
        {
            var json = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, string>>(req.Body);

            string name = json != null && json.ContainsKey("name") ? json["name"] : "world";

            return new HttpResponse
            {
                Body = $"Hello from POST, {name}"
            };
        });

        router.Register("POST", "/shorten", (req) =>
        {
            var json =
                JsonSerializer.Deserialize<Dictionary<string, string>>(req.Body);

            if (json == null || !json.ContainsKey("url"))
            {
                return new HttpResponse
                {
                    StatusCode = 400,
                    Body = "Missing url"
                };
            }

            string longUrl = json["url"];

            string shortCode = ShortCodeGenerator.Generate();

            store.Save(shortCode, longUrl);

            return new HttpResponse
            {
                ContentType = "application/json",
                Body = JsonSerializer.Serialize(new
                {
                    shortCode
                })
            };
        });

        router.Register("GET", "/internal/health", (req) =>
        {
            bool cacheHealthy = SystemState.CacheHealthy;

            return new HttpResponse
            {
                ContentType = "application/json",
                Body = JsonSerializer.Serialize(new
                {
                    status = cacheHealthy ? "healthy" : "degraded",
                    service = "url-shortener",
                    timestamp = DateTimeOffset.UtcNow,

                    dependencies = new
                    {
                        cache = new
                        {
                            status = cacheHealthy
                                ? "healthy"
                                : "unhealthy",

                            connected = cacheHealthy
                        }
                    }
                })
            };
        });

        router.Register("GET", "/internal/metrics", (req) =>
        {
            bool cacheHealthy = SystemState.CacheHealthy;

            var metrics = cacheHealthy
                ? new
                {
                    requestsPerMinute = 1240,
                    averageLatencyMs = 45,
                    p95LatencyMs = 90,
                    errorRate = 0.002,
                    cacheHitRate = 0.93
                }
                : new
                {
                    requestsPerMinute = 1240,
                    averageLatencyMs = 780,
                    p95LatencyMs = 2150,
                    errorRate = 0.08,
                    cacheHitRate = 0.03
                };

            return new HttpResponse
            {
                ContentType = "application/json",
                Body = JsonSerializer.Serialize(metrics)
            };
        });

        router.Register("POST", "/internal/demo/cache/fail", (req) =>
        {
            SystemState.CacheHealthy = false;

            return new HttpResponse
            {
                ContentType = "application/json",
                Body = JsonSerializer.Serialize(new
                {
                    status = "success",
                    message = "Demo cache failure injected.",
                    cacheHealthy = SystemState.CacheHealthy
                })
            };
        });

        router.Register("POST", "/internal/demo/cache/recover", (req) =>
        {
            SystemState.CacheHealthy = true;

            return new HttpResponse
            {
                ContentType = "application/json",
                Body = JsonSerializer.Serialize(new
                {
                    status = "success",
                    message = "Demo cache recovered.",
                    cacheHealthy = SystemState.CacheHealthy
                })
            };
        });

        router.Register("GET", "/{shortCode}", (req) =>
        {
            string code = req.RouteParameters["shortCode"];

            string? longUrl = store.Get(code);

            if (longUrl == null)
            {
                return new HttpResponse
                {
                    StatusCode = 404,
                    Body = "Short URL not found"
                };
            }

            return new HttpResponse
            {
                Location = longUrl
            };
        });

        listener.Start();
        Console.WriteLine($"Server running on http://localhost:{port}");

        while (true)
        {
            var client = await listener.AcceptTcpClientAsync();
            _ = HandleClient(client, router, store); // fire-and-forget
        }
    }

    public class UrlStore
    {
        private readonly Dictionary<string, string> urls = new();

        public void Save(string shortCode, string longUrl)
        {
            urls[shortCode] = longUrl;
        }

        public string? Get(string shortCode)
        {
            return urls.TryGetValue(shortCode, out var url)
                ? url
                : null;
        }
    }

    public static class ShortCodeGenerator
    {
        private const string Alphabet =
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";

        public static string Generate(int length = 6)
        {
            var random = Random.Shared;

            return new string(
                Enumerable.Range(0, length)
                    .Select(_ => Alphabet[random.Next(Alphabet.Length)])
                    .ToArray());
        }
    }
    public class HttpRequest
    {
        public string Method { get; set; } = "";
        public string Path { get; set; } = "";
        public Dictionary<string, string> Headers { get; set; } = new();
        public Dictionary<string, string> Query { get; set; } = new();
        public Dictionary<string, string> RouteParameters { get; set; } = new();
        public string Body { get; set; } = "";
    }

    public class HttpResponse
    {
        public int StatusCode { get; set; } = 200;
        public string ContentType { get; set; } = "text/plain";
        public string Body { get; set; } = "";
        public string? Location { get; set; }


        public string ToHttpString()
        {
            string statusText = StatusCode switch
            {
                200 => "OK",
                404 => "Not Found",
                _ => "OK"
            };
            if (!string.IsNullOrEmpty(Location))
            {
                return
                    $"HTTP/1.1 302 Found\r\n" +
                    $"Location: {Location}\r\n" +
                    "Content-Length: 0\r\n" +
                    "Connection: close\r\n\r\n";
            }
            return
                $"HTTP/1.1 {StatusCode} {statusText}\r\n" +
                $"Content-Type: {ContentType}\r\n" +
                $"Content-Length: {Body.Length}\r\n" +
                "Connection: close\r\n" +
                "\r\n" +
                Body;
        }
    }

    public class Router
    {
        private readonly List<Route> routes = new();

        public void Register(string method,string template,Func<HttpRequest, HttpResponse> handler)
        {
            routes.Add(new Route
            {
                Method = method,
                Template = template,
                Handler = handler
            });
        }

        public HttpResponse Route(HttpRequest request)
        {
            foreach (var route in routes)
            {
                if (route.Method != request.Method)
                    continue;

                request.RouteParameters.Clear();

                if (MatchRoute(route.Template, request.Path, request))
                {
                    return route.Handler(request);
                }
            }

            return new HttpResponse
            {
                StatusCode = 404,
                Body = "Not Found"
            };
        }

        private bool MatchRoute(string template, string path, HttpRequest request)
        {
            var templateParts = template.Trim('/').Split('/');
            var pathParts = path.Trim('/').Split('/');

            if (templateParts.Length != pathParts.Length)
                return false;

            for (int i = 0; i < templateParts.Length; i++)
            {
                var templatePart = templateParts[i];
                var pathPart = pathParts[i];

                if (templatePart.StartsWith("{") &&
                    templatePart.EndsWith("}"))
                {
                    string parameter =
                        templatePart[1..^1];

                    request.RouteParameters[parameter] = pathPart;
                }
                else if (templatePart != pathPart)
                {
                    return false;
                }
            }

            return true;
        }
    }

    public class Route
    {
        public string Method { get; set; } = "";

        public string Template { get; set; } = "";

        public Func<HttpRequest, HttpResponse> Handler { get; set; } = default!;
    }

    static async Task HandleClient(TcpClient client, Router router, UrlStore store)
    {
        using var stream = client.GetStream();
        using var reader = new StreamReader(stream, Encoding.UTF8);

        // 🔹 1. Read request line
        string? requestLine = await reader.ReadLineAsync();
        if (string.IsNullOrEmpty(requestLine))
        {
            client.Close();
            return;
        }

        var parts = requestLine.Split(' ');
        string method = parts[0];
        string fullPath = parts[1];

        
        // 🔹 2. Parse path + query params
        var uri = new Uri("http://localhost" + fullPath);
        string path = uri.AbsolutePath;
        var queryParams = ParseQueryParams(uri.Query);

        // 🔹 3. Read headers
        var headers = new Dictionary<string, string>();

        string? line;
        while (!string.IsNullOrEmpty(line = await reader.ReadLineAsync()))
        {
            var headerParts = line.Split(": ", 2);
            if (headerParts.Length == 2)
            {
                headers[headerParts[0]] = headerParts[1];
            }
        }

        Console.WriteLine($"Method: {method}");
        Console.WriteLine($"Path: {path}");

        foreach (var key in headers.Keys)
        {
            Console.WriteLine($"{key}: {headers[key]}");
        }

        // 🔹 4. Basic routing with query param
        string body = "";

        if (headers.ContainsKey("Content-Length"))
        {
            int contentLength = int.Parse(headers["Content-Length"]);

            char[] buffer = new char[contentLength];
            int totalRead = 0;

            while (totalRead < contentLength)
            {
                int read = await reader.ReadAsync(buffer, totalRead, contentLength - totalRead);
                if (read == 0) break;
                totalRead += read;
            }

            body = new string(buffer, 0, totalRead);
        }

        Dictionary<string, string>? jsonData = null;

        if (!string.IsNullOrEmpty(body))
        {
            jsonData = JsonSerializer.Deserialize<Dictionary<string, string>>(body);
        }

        var request = new HttpRequest
        {
            Method = method,
            Path = path,
            Headers = headers,
            Query = queryParams,
            Body = body
        };
        //string responseBody;



        // 🔹 5. Send response
        HttpResponse response = router.Route(request);

        //router.Register("GET", "/{shortCode}", req =>
        //{
        //    string code = req.RouteParameters["shortCode"];

        //    string? longUrl = store.Get(code);

        //    if (longUrl == null)
        //    {
        //        return new HttpResponse
        //        {
        //            StatusCode = 404,
        //            Body = "Short URL not found"
        //        };
        //    }

        //    return new HttpResponse
        //    {
        //        Location = longUrl
        //    };
        //});
        string responseString = response.ToHttpString();

        byte[] responseBytes =
            Encoding.UTF8.GetBytes(responseString);

        await stream.WriteAsync(
            responseBytes,
            0,
            responseBytes.Length);

        client.Close();
    }

    static Dictionary<string, string> ParseQueryParams(string query)
    {
        var result = new Dictionary<string, string>();

        if (string.IsNullOrEmpty(query))
            return result;

        // Remove leading '?'
        if (query.StartsWith("?"))
            query = query.Substring(1);

        var pairs = query.Split('&', StringSplitOptions.RemoveEmptyEntries);

        foreach (var pair in pairs)
        {
            var kv = pair.Split('=', 2);
            var key = Uri.UnescapeDataString(kv[0]);
            var value = kv.Length > 1 ? Uri.UnescapeDataString(kv[1]) : "";

            result[key] = value;
        }

        return result;
    }
}
