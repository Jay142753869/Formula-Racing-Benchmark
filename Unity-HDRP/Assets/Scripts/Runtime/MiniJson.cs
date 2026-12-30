using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace FormulaBenchmark.HDRP
{
    /// <summary>
    /// Zero-dependency RFC 8259 JSON parser and serializer for Formula Racing Benchmark configs and telemetry.
    /// Produces Dictionary&lt;string, object&gt;, List&lt;object&gt;, string, double, long, bool, or null.
    /// </summary>
    public static class MiniJson
    {
        public static object Deserialize(string json)
        {
            if (string.IsNullOrEmpty(json))
            {
                return null;
            }

            return Parser.Parse(json);
        }

        public static string Serialize(object obj, bool pretty = false)
        {
            return Serializer.Serialize(obj, pretty);
        }

        private sealed class Parser : IDisposable
        {
            private const string WordBreak = "{}[],:\"";
            private StringReader _reader;

            private Parser(string jsonString)
            {
                _reader = new StringReader(jsonString);
            }

            public static object Parse(string jsonString)
            {
                using (var instance = new Parser(jsonString))
                {
                    return instance.ParseValue();
                }
            }

            public void Dispose()
            {
                if (_reader != null)
                {
                    _reader.Dispose();
                    _reader = null;
                }
            }

            private enum Token
            {
                None,
                CurlyOpen,
                CurlyClose,
                SquaredOpen,
                SquaredClose,
                Colon,
                Comma,
                String,
                Number,
                True,
                False,
                Null
            }

            private Dictionary<string, object> ParseObject()
            {
                var table = new Dictionary<string, object>(StringComparer.Ordinal);
                _reader.Read(); // '{'

                while (true)
                {
                    switch (NextToken)
                    {
                        case Token.None:
                            return null;
                        case Token.Comma:
                            continue;
                        case Token.CurlyClose:
                            return table;
                        default:
                            string name = ParseString();
                            if (name == null)
                            {
                                return null;
                            }

                            if (NextToken != Token.Colon)
                            {
                                return null;
                            }

                            _reader.Read(); // ':'
                            table[name] = ParseValue();
                            break;
                    }
                }
            }

            private List<object> ParseArray()
            {
                var array = new List<object>();
                _reader.Read(); // '['

                bool parsing = true;
                while (parsing)
                {
                    Token nextToken = NextToken;
                    switch (nextToken)
                    {
                        case Token.None:
                            return null;
                        case Token.Comma:
                            continue;
                        case Token.SquaredClose:
                            parsing = false;
                            break;
                        default:
                            object value = ParseByToken(nextToken);
                            array.Add(value);
                            break;
                    }
                }

                return array;
            }

            private object ParseValue()
            {
                Token nextToken = NextToken;
                return ParseByToken(nextToken);
            }

            private object ParseByToken(Token token)
            {
                switch (token)
                {
                    case Token.String:
                        return ParseString();
                    case Token.Number:
                        return ParseNumber();
                    case Token.CurlyOpen:
                        return ParseObject();
                    case Token.SquaredOpen:
                        return ParseArray();
                    case Token.True:
                        return true;
                    case Token.False:
                        return false;
                    case Token.Null:
                        return null;
                    default:
                        return null;
                }
            }

            private string ParseString()
            {
                var s = new StringBuilder();
                _reader.Read(); // opening '"'

                bool parsing = true;
                while (parsing)
                {
                    if (_reader.Peek() == -1)
                    {
                        break;
                    }

                    char c = NextChar;
                    switch (c)
                    {
                        case '"':
                            parsing = false;
                            break;
                        case '\\':
                            if (_reader.Peek() == -1)
                            {
                                parsing = false;
                                break;
                            }

                            c = NextChar;
                            switch (c)
                            {
                                case '"':
                                case '\\':
                                case '/':
                                    s.Append(c);
                                    break;
                                case 'b':
                                    s.Append('\b');
                                    break;
                                case 'f':
                                    s.Append('\f');
                                    break;
                                case 'n':
                                    s.Append('\n');
                                    break;
                                case 'r':
                                    s.Append('\r');
                                    break;
                                case 't':
                                    s.Append('\t');
                                    break;
                                case 'u':
                                    var hex = new char[4];
                                    for (int i = 0; i < 4; i++)
                                    {
                                        hex[i] = NextChar;
                                    }

                                    s.Append((char)Convert.ToInt32(new string(hex), 16));
                                    break;
                            }
                            break;
                        default:
                            s.Append(c);
                            break;
                    }
                }

                return s.ToString();
            }

            private object ParseNumber()
            {
                string number = NextWord;
                if (number.IndexOf('.') == -1 && number.IndexOf('e') == -1 && number.IndexOf('E') == -1)
                {
                    if (long.TryParse(number, NumberStyles.Integer, CultureInfo.InvariantCulture, out long parsedInt))
                    {
                        return parsedInt;
                    }
                }

                if (double.TryParse(number, NumberStyles.Float, CultureInfo.InvariantCulture, out double parsedDouble))
                {
                    return parsedDouble;
                }

                return 0.0;
            }

            private void EatWhitespace()
            {
                while (_reader.Peek() != -1 && char.IsWhiteSpace(PeekChar))
                {
                    _reader.Read();
                }
            }

            private char PeekChar => Convert.ToChar(_reader.Peek());

            private char NextChar => Convert.ToChar(_reader.Read());

            private string NextWord
            {
                get
                {
                    var word = new StringBuilder();
                    while (_reader.Peek() != -1 && !IsWordBreak(PeekChar))
                    {
                        word.Append(NextChar);
                    }

                    return word.ToString();
                }
            }

            private Token NextToken
            {
                get
                {
                    EatWhitespace();
                    if (_reader.Peek() == -1)
                    {
                        return Token.None;
                    }

                    switch (PeekChar)
                    {
                        case '{':
                            return Token.CurlyOpen;
                        case '}':
                            _reader.Read();
                            return Token.CurlyClose;
                        case '[':
                            return Token.SquaredOpen;
                        case ']':
                            _reader.Read();
                            return Token.SquaredClose;
                        case ',':
                            _reader.Read();
                            return Token.Comma;
                        case '"':
                            return Token.String;
                        case ':':
                            return Token.Colon;
                        case '0':
                        case '1':
                        case '2':
                        case '3':
                        case '4':
                        case '5':
                        case '6':
                        case '7':
                        case '8':
                        case '9':
                        case '-':
                            return Token.Number;
                    }

                    switch (NextWord)
                    {
                        case "false":
                            return Token.False;
                        case "true":
                            return Token.True;
                        case "null":
                            return Token.Null;
                    }

                    return Token.None;
                }
            }

            private static bool IsWordBreak(char c)
            {
                return char.IsWhiteSpace(c) || WordBreak.IndexOf(c) != -1;
            }
        }

        private sealed class Serializer
        {
            private readonly StringBuilder _builder;
            private readonly bool _pretty;

            private Serializer(bool pretty)
            {
                _builder = new StringBuilder(512);
                _pretty = pretty;
            }

            public static string Serialize(object obj, bool pretty)
            {
                var instance = new Serializer(pretty);
                instance.SerializeValue(obj, 0);
                return instance._builder.ToString();
            }

            private void AppendIndent(int depth)
            {
                if (!_pretty)
                {
                    return;
                }

                for (int i = 0; i < depth; i++)
                {
                    _builder.Append("  ");
                }
            }

            private void SerializeValue(object value, int depth)
            {
                if (value == null)
                {
                    _builder.Append("null");
                }
                else if (value is string str)
                {
                    SerializeString(str);
                }
                else if (value is bool b)
                {
                    _builder.Append(b ? "true" : "false");
                }
                else if (value is IDictionary dict)
                {
                    SerializeObject(dict, depth);
                }
                else if (value is IList list)
                {
                    SerializeArray(list, depth);
                }
                else if (value is char c)
                {
                    SerializeString(c.ToString());
                }
                else
                {
                    SerializeOther(value);
                }
            }

            private void SerializeObject(IDictionary obj, int depth)
            {
                bool first = true;
                _builder.Append('{');

                foreach (object e in obj.Keys)
                {
                    if (!first)
                    {
                        _builder.Append(',');
                    }

                    if (_pretty)
                    {
                        _builder.Append('\n');
                        AppendIndent(depth + 1);
                    }

                    SerializeString(e.ToString());
                    _builder.Append(_pretty ? ": " : ":");
                    SerializeValue(obj[e], depth + 1);
                    first = false;
                }

                if (_pretty && !first)
                {
                    _builder.Append('\n');
                    AppendIndent(depth);
                }

                _builder.Append('}');
            }

            private void SerializeArray(IList anArray, int depth)
            {
                _builder.Append('[');
                bool first = true;

                for (int i = 0; i < anArray.Count; i++)
                {
                    if (!first)
                    {
                        _builder.Append(',');
                    }

                    if (_pretty)
                    {
                        _builder.Append('\n');
                        AppendIndent(depth + 1);
                    }

                    SerializeValue(anArray[i], depth + 1);
                    first = false;
                }

                if (_pretty && !first)
                {
                    _builder.Append('\n');
                    AppendIndent(depth);
                }

                _builder.Append(']');
            }

            private void SerializeString(string str)
            {
                _builder.Append('"');
                for (int i = 0; i < str.Length; i++)
                {
                    char c = str[i];
                    switch (c)
                    {
                        case '"':
                            _builder.Append("\\\"");
                            break;
                        case '\\':
                            _builder.Append("\\\\");
                            break;
                        case '\b':
                            _builder.Append("\\b");
                            break;
                        case '\f':
                            _builder.Append("\\f");
                            break;
                        case '\n':
                            _builder.Append("\\n");
                            break;
                        case '\r':
                            _builder.Append("\\r");
                            break;
                        case '\t':
                            _builder.Append("\\t");
                            break;
                        default:
                            int codepoint = Convert.ToInt32(c);
                            if (codepoint >= 32 && codepoint <= 126)
                            {
                                _builder.Append(c);
                            }
                            else
                            {
                                _builder.Append("\\u");
                                _builder.Append(codepoint.ToString("x4", CultureInfo.InvariantCulture));
                            }
                            break;
                    }
                }

                _builder.Append('"');
            }

            private void SerializeOther(object value)
            {
                if (value is float f)
                {
                    if (float.IsNaN(f) || float.IsInfinity(f))
                    {
                        _builder.Append("0");
                    }
                    else
                    {
                        _builder.Append(f.ToString("R", CultureInfo.InvariantCulture));
                    }
                }
                else if (value is double d)
                {
                    if (double.IsNaN(d) || double.IsInfinity(d))
                    {
                        _builder.Append("0");
                    }
                    else
                    {
                        _builder.Append(d.ToString("R", CultureInfo.InvariantCulture));
                    }
                }
                else if (value is int || value is uint || value is long || value is ulong ||
                         value is short || value is ushort || value is byte || value is sbyte ||
                         value is decimal)
                {
                    _builder.Append(Convert.ToString(value, CultureInfo.InvariantCulture));
                }
                else
                {
                    SerializeString(value.ToString());
                }
            }
        }
    }
}
