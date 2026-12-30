using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace FormulaBenchmark.URP
{
    /// <summary>
    /// Lightweight, zero-dependency JSON parser and serializer supporting nested objects,
    /// arbitrary arrays, floating-point scientific notation, booleans, and nulls.
    /// Used to deserialize all Formula-Racing-Benchmark contract JSON files reliably without
    /// Unity JsonUtility's limitations on nested arrays and dictionaries.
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

        public static string Serialize(object obj, bool pretty = true)
        {
            return Serializer.Serialize(obj, pretty);
        }

        private sealed class Parser : IDisposable
        {
            private const string WordBreak = "{}[],:\"";
            private StringReader m_Json;

            private Parser(string jsonString)
            {
                m_Json = new StringReader(jsonString);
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
                m_Json?.Dispose();
                m_Json = null;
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
                m_Json.Read(); // consume '{'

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
                            m_Json.Read(); // consume ':'
                            table[name] = ParseValue();
                            break;
                    }
                }
            }

            private List<object> ParseArray()
            {
                var array = new List<object>();
                m_Json.Read(); // consume '['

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
                var sb = new StringBuilder();
                m_Json.Read(); // opening quote

                bool parsing = true;
                while (parsing)
                {
                    if (m_Json.Peek() == -1)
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
                            if (m_Json.Peek() == -1)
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
                                    sb.Append(c);
                                    break;
                                case 'b':
                                    sb.Append('\b');
                                    break;
                                case 'f':
                                    sb.Append('\f');
                                    break;
                                case 'n':
                                    sb.Append('\n');
                                    break;
                                case 'r':
                                    sb.Append('\r');
                                    break;
                                case 't':
                                    sb.Append('\t');
                                    break;
                                case 'u':
                                    var hex = new char[4];
                                    for (int i = 0; i < 4; i++)
                                    {
                                        hex[i] = NextChar;
                                    }
                                    sb.Append((char)Convert.ToInt32(new string(hex), 16));
                                    break;
                            }
                            break;
                        default:
                            sb.Append(c);
                            break;
                    }
                }

                return sb.ToString();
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
                while (m_Json.Peek() != -1 && char.IsWhiteSpace(PeekChar))
                {
                    m_Json.Read();
                }
            }

            private char PeekChar => Convert.ToChar(m_Json.Peek());
            private char NextChar => Convert.ToChar(m_Json.Read());

            private string NextWord
            {
                get
                {
                    var word = new StringBuilder();
                    while (m_Json.Peek() != -1 && !IsWordBreak(PeekChar))
                    {
                        word.Append(NextChar);
                    }
                    return word.ToString();
                }
            }

            private static bool IsWordBreak(char c)
            {
                return char.IsWhiteSpace(c) || WordBreak.IndexOf(c) != -1;
            }

            private Token NextToken
            {
                get
                {
                    EatWhitespace();
                    if (m_Json.Peek() == -1)
                    {
                        return Token.None;
                    }

                    switch (PeekChar)
                    {
                        case '{':
                            return Token.CurlyOpen;
                        case '}':
                            m_Json.Read();
                            return Token.CurlyClose;
                        case '[':
                            return Token.SquaredOpen;
                        case ']':
                            m_Json.Read();
                            return Token.SquaredClose;
                        case ',':
                            m_Json.Read();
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
        }

        private sealed class Serializer
        {
            private readonly StringBuilder m_Builder = new StringBuilder();
            private readonly bool m_Pretty;

            private Serializer(bool pretty)
            {
                m_Pretty = pretty;
            }

            public static string Serialize(object obj, bool pretty)
            {
                var instance = new Serializer(pretty);
                instance.SerializeValue(obj, 0);
                return instance.m_Builder.ToString();
            }

            private void AppendIndent(int depth)
            {
                if (!m_Pretty)
                {
                    return;
                }
                for (int i = 0; i < depth; i++)
                {
                    m_Builder.Append("  ");
                }
            }

            private void SerializeValue(object value, int depth)
            {
                if (value == null)
                {
                    m_Builder.Append("null");
                }
                else if (value is string str)
                {
                    SerializeString(str);
                }
                else if (value is bool b)
                {
                    m_Builder.Append(b ? "true" : "false");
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
                m_Builder.Append('{');
                bool first = true;
                foreach (DictionaryEntry entry in obj)
                {
                    if (!first)
                    {
                        m_Builder.Append(',');
                    }
                    if (m_Pretty)
                    {
                        m_Builder.Append('\n');
                        AppendIndent(depth + 1);
                    }
                    SerializeString(entry.Key.ToString());
                    m_Builder.Append(m_Pretty ? ": " : ":");
                    SerializeValue(entry.Value, depth + 1);
                    first = false;
                }
                if (!first && m_Pretty)
                {
                    m_Builder.Append('\n');
                    AppendIndent(depth);
                }
                m_Builder.Append('}');
            }

            private void SerializeArray(IList array, int depth)
            {
                m_Builder.Append('[');
                bool first = true;
                bool complex = false;
                for (int i = 0; i < array.Count; i++)
                {
                    if (array[i] is IDictionary || array[i] is IList)
                    {
                        complex = true;
                        break;
                    }
                }

                foreach (object obj in array)
                {
                    if (!first)
                    {
                        m_Builder.Append(',');
                        if (m_Pretty && !complex)
                        {
                            m_Builder.Append(' ');
                        }
                    }
                    if (m_Pretty && complex)
                    {
                        m_Builder.Append('\n');
                        AppendIndent(depth + 1);
                    }
                    SerializeValue(obj, depth + 1);
                    first = false;
                }
                if (!first && m_Pretty && complex)
                {
                    m_Builder.Append('\n');
                    AppendIndent(depth);
                }
                m_Builder.Append(']');
            }

            private void SerializeString(string str)
            {
                m_Builder.Append('"');
                foreach (char c in str)
                {
                    switch (c)
                    {
                        case '"': m_Builder.Append("\\\""); break;
                        case '\\': m_Builder.Append("\\\\"); break;
                        case '\b': m_Builder.Append("\\b"); break;
                        case '\f': m_Builder.Append("\\f"); break;
                        case '\n': m_Builder.Append("\\n"); break;
                        case '\r': m_Builder.Append("\\r"); break;
                        case '\t': m_Builder.Append("\\t"); break;
                        default:
                            int codepoint = Convert.ToInt32(c);
                            if (codepoint >= 32 && codepoint <= 126)
                            {
                                m_Builder.Append(c);
                            }
                            else
                            {
                                m_Builder.Append("\\u");
                                m_Builder.Append(codepoint.ToString("x4", CultureInfo.InvariantCulture));
                            }
                            break;
                    }
                }
                m_Builder.Append('"');
            }

            private void SerializeOther(object value)
            {
                if (value is float f)
                {
                    if (float.IsNaN(f) || float.IsInfinity(f))
                    {
                        m_Builder.Append("0");
                    }
                    else
                    {
                        m_Builder.Append(f.ToString("R", CultureInfo.InvariantCulture));
                    }
                }
                else if (value is double d)
                {
                    if (double.IsNaN(d) || double.IsInfinity(d))
                    {
                        m_Builder.Append("0");
                    }
                    else
                    {
                        m_Builder.Append(d.ToString("R", CultureInfo.InvariantCulture));
                    }
                }
                else if (value is int || value is uint || value is long || value is ulong || value is short || value is ushort || value is byte || value is sbyte || value is decimal)
                {
                    m_Builder.Append(Convert.ToString(value, CultureInfo.InvariantCulture));
                }
                else
                {
                    SerializeString(value.ToString());
                }
            }
        }
    }
}
