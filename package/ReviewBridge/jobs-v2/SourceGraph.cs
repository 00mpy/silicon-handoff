using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Reflection;

var manifest = JsonSerializer.Deserialize<string[]>(Console.In.ReadToEnd())!;
var common = CSharpSyntaxTree.ParseText(
    "global using System; global using System.Collections.Generic; global using System.Linq; global using System.IO; global using System.Threading; global using System.Threading.Tasks;",
    path: "");
var trees = manifest.Select(path => CSharpSyntaxTree.ParseText(File.ReadAllText(path), path: path)).ToArray();
var tpa = ((string)AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES")!).Split(Path.PathSeparator);
var refs = tpa.Where(p => Path.GetFileName(p).StartsWith("System.") || Path.GetFileName(p) == "System.dll")
              .Select(p => MetadataReference.CreateFromFile(p));
var compilation = CSharpCompilation.Create("LocalSnapshot").AddSyntaxTrees(trees.Append(common)).AddReferences(refs);
var nodes = new List<object>();
var edges = new List<object>();
var ids = new Dictionary<ISymbol, int>(SymbolEqualityComparer.Default);
var models = trees.ToDictionary(t => t, t => compilation.GetSemanticModel(t));
foreach (var t in trees) {
    var m = models[t];
    foreach (var decl in t.GetRoot().DescendantNodes().OfType<BaseMethodDeclarationSyntax>()) {
        if (nodes.Count >= 2200) break;
        if (m.GetDeclaredSymbol(decl) is not IMethodSymbol method || ids.ContainsKey(method.OriginalDefinition)) continue;
        ids[method.OriginalDefinition] = nodes.Count;
        nodes.Add(new { id = nodes.Count, name = method.ToDisplayString(), path = t.FilePath,
            line = decl.GetLocation().GetLineSpan().StartLinePosition.Line + 1 });
    }
}
int unresolved = 0;
foreach (var t in trees) {
    var m = models[t];
    foreach (var call in t.GetRoot().DescendantNodes().Where(n =>
        n is InvocationExpressionSyntax or ObjectCreationExpressionSyntax or ImplicitObjectCreationExpressionSyntax)) {
        if (edges.Count >= 4500) break;
        var owner = call.Ancestors().OfType<BaseMethodDeclarationSyntax>().FirstOrDefault();
        if (owner == null || m.GetDeclaredSymbol(owner) is not IMethodSymbol caller || !ids.TryGetValue(caller.OriginalDefinition, out var from))
            continue;
        if (m.GetSymbolInfo(call).Symbol is not IMethodSymbol callee) { unresolved++; continue; }
        var destination = (callee.ReducedFrom ?? callee).OriginalDefinition;
        if (!ids.TryGetValue(destination, out var to)) continue;
        edges.Add(new { from, to, line = call.GetLocation().GetLineSpan().StartLinePosition.Line + 1 });
    }
}
Console.Write(JsonSerializer.Serialize(new { nodes, edges, unresolved }));
