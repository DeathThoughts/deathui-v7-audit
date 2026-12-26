import com.android.tools.smali.dexlib2.AccessFlags;
import com.android.tools.smali.dexlib2.DexFileFactory;
import com.android.tools.smali.dexlib2.HiddenApiRestriction;
import com.android.tools.smali.dexlib2.Opcode;
import com.android.tools.smali.dexlib2.Opcodes;
import com.android.tools.smali.dexlib2.builder.BuilderInstruction;
import com.android.tools.smali.dexlib2.builder.MutableMethodImplementation;
import com.android.tools.smali.dexlib2.builder.instruction.BuilderInstruction10x;
import com.android.tools.smali.dexlib2.builder.instruction.BuilderInstruction11x;
import com.android.tools.smali.dexlib2.builder.instruction.BuilderInstruction35c;
import com.android.tools.smali.dexlib2.builder.instruction.BuilderInstruction3rc;
import com.android.tools.smali.dexlib2.dexbacked.DexBackedDexFile;
import com.android.tools.smali.dexlib2.iface.Annotation;
import com.android.tools.smali.dexlib2.iface.AnnotationElement;
import com.android.tools.smali.dexlib2.iface.ClassDef;
import com.android.tools.smali.dexlib2.iface.Field;
import com.android.tools.smali.dexlib2.iface.Method;
import com.android.tools.smali.dexlib2.iface.MethodImplementation;
import com.android.tools.smali.dexlib2.iface.MultiDexContainer;
import com.android.tools.smali.dexlib2.iface.instruction.FiveRegisterInstruction;
import com.android.tools.smali.dexlib2.iface.instruction.Instruction;
import com.android.tools.smali.dexlib2.iface.instruction.NarrowLiteralInstruction;
import com.android.tools.smali.dexlib2.iface.instruction.OneRegisterInstruction;
import com.android.tools.smali.dexlib2.iface.instruction.ReferenceInstruction;
import com.android.tools.smali.dexlib2.iface.instruction.RegisterRangeInstruction;
import com.android.tools.smali.dexlib2.iface.instruction.TwoRegisterInstruction;
import com.android.tools.smali.dexlib2.iface.reference.FieldReference;
import com.android.tools.smali.dexlib2.iface.reference.MethodReference;
import com.android.tools.smali.dexlib2.iface.reference.Reference;
import com.android.tools.smali.dexlib2.iface.reference.TypeReference;
import com.android.tools.smali.dexlib2.iface.value.ArrayEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.BooleanEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.ByteEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.CharEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.DoubleEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.EncodedValue;
import com.android.tools.smali.dexlib2.iface.value.FloatEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.IntEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.LongEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.ShortEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.StringEncodedValue;
import com.android.tools.smali.dexlib2.iface.value.TypeEncodedValue;
import com.android.tools.smali.dexlib2.immutable.ImmutableClassDef;
import com.android.tools.smali.dexlib2.immutable.ImmutableField;
import com.android.tools.smali.dexlib2.immutable.ImmutableMethod;
import com.android.tools.smali.dexlib2.immutable.reference.ImmutableMethodReference;
import com.android.tools.smali.dexlib2.util.MethodUtil;
import com.android.tools.smali.dexlib2.util.ReferenceUtil;
import com.android.tools.smali.dexlib2.writer.io.FileDataStore;
import com.android.tools.smali.dexlib2.writer.pool.DexPool;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import jdk.internal.org.objectweb.asm.ClassWriter;

/**
 * Puts the Afterlife hooks into the code of the system image.
 *
 * <p>No code of Samsung is in this repository. hooks.txt names the methods to change, and the hooks are static
 * methods written in Java. None of the changes needs another register, so the code around them stays as it is:
 *
 * <pre>
 * take  METHOD                CLASS   the hook gets the call. The original goes on as real$name.
 * call  METHOD  CALLED  N     CLASS   the N calls of CALLED in the method go to the hook.
 * read  METHOD  FIELD   N     CLASS   the N places where the method reads the field ask the hook.
 * const METHOD  NUMBER  N     CLASS.name   the N places that load the number ask the hook.
 * start METHOD                CLASS.name   the method calls the hook first.
 * open  CLASS or MEMBER               other classes may use it.
 * </pre>
 *
 * A hook has the name of the method or field, and gets the object as its first parameter where there is one.
 */
public final class Dex {
    static final String REAL = "real$", OURS = "Lcom/deathui/";

    public static void main(String[] args) throws Exception {
        List<String> rest = List.of(args).subList(1, args.length);
        switch (args[0]) {
            case "stubs" -> stubs(Path.of(rest.get(0)), Rules.read(rest.get(1)), rest.subList(2, rest.size()));
            case "edit" -> edit(Rules.read(rest.get(0)), rest.get(1), Path.of(rest.get(2)), Path.of(rest.get(3)));
            case "hide" -> hide(Path.of(rest.get(0)), Path.of(rest.get(1)));
            case "check" -> check(rest.subList(0, rest.indexOf("--")), rest.subList(rest.indexOf("--") + 1, rest.size()));
            case "same" -> same(rest.get(0), rest.get(1));
            default -> throw new IllegalArgumentException(args[0]);
        }
    }

    // The rules

    record Rule(String file, String kind, String place, String what, int count, String hook) {
        String owner() {
            return place.contains("->") ? place.substring(0, place.indexOf("->")) : place;
        }
    }

    static final class Rules {
        static List<Rule> read(String path) throws Exception {
            List<Rule> out = new ArrayList<>();
            String file = null;
            for (String line : Files.readAllLines(Path.of(path))) {
                line = line.replaceFirst("(^|\\s)#.*", "").strip();
                if (line.isEmpty()) continue;
                if (line.startsWith("[")) {
                    file = line.substring(1, line.length() - 1);
                    continue;
                }
                String[] part = line.split("\\s+");
                out.add(switch (part[0] + part.length) {
                    case "take3", "start3" -> new Rule(file, part[0], part[1], null, 1, part[2]);
                    case "call5", "read5", "const5" -> new Rule(file, part[0], part[1], part[2], Integer.parseInt(part[3]), part[4]);
                    case "open2" -> new Rule(file, part[0], part[1], null, 1, null);
                    default -> throw new IllegalArgumentException("not a rule: " + line);
                });
            }
            return out;
        }
    }

    static String type(String name) {
        return "L" + name.replace('.', '/') + ";";
    }

    // Reading

    /** The dex files of a jar, an APK or a folder, in the order in which Android looks through them. */
    static Map<String, DexBackedDexFile> load(String path) throws Exception {
        Map<String, DexBackedDexFile> out = new TreeMap<>((a, b) -> number(a) - number(b));
        File file = new File(path);
        if (file.isDirectory() || path.endsWith(".dex")) {
            for (File dex : file.isDirectory() ? file.listFiles((dir, name) -> name.endsWith(".dex")) : new File[] {file}) {
                out.put(dex.getName(), DexFileFactory.loadDexFile(dex, null));
            }
            return out;
        }
        MultiDexContainer<? extends DexBackedDexFile> container = DexFileFactory.loadDexContainer(file, null);
        for (String name : container.getDexEntryNames()) out.put(name, container.getEntry(name).getDexFile());
        return out;
    }

    /** classes.dex is 1, classes2.dex is 2. A container has its parts behind a slash or a number. */
    static int number(String name) {
        String[] digits = name.replaceAll("[^0-9]+", " ").strip().split(" ");
        int out = 0;
        for (String part : digits) if (!part.isEmpty()) out = out * 100 + Integer.parseInt(part);
        return out;
    }

    static String key(MethodReference method) {
        return ReferenceUtil.getMethodDescriptor(method, false);
    }

    // Changing

    static void edit(List<Rule> all, String name, Path in, Path out) throws Exception {
        Map<String, List<Rule>> rules = new HashMap<>();
        for (Rule rule : all) if (rule.file.equals(name)) rules.computeIfAbsent(rule.owner(), k -> new ArrayList<>()).add(rule);
        Files.createDirectories(out);
        int number = 0;
        for (var entry : load(in.toString()).entrySet()) {
            number++;
            DexBackedDexFile dex = entry.getValue();
            boolean container = number(entry.getKey()) != 0 && !entry.getKey().matches("classes\\d*\\.dex");
            Set<String> here = new HashSet<>(rules.keySet());
            here.retainAll(dex.getClasses().stream().map(ClassDef::getType).toList());
            if (here.isEmpty() && !container && dex.getOpcodes().api < 36) continue;
            List<ClassDef> classes = new ArrayList<>();
            for (ClassDef def : dex.getClasses()) classes.add(here.contains(def.getType()) ? change(def, rules.remove(def.getType())) : def);
            String file = number == 1 ? "classes.dex" : "classes" + number + ".dex";
            write(classes, out.resolve(file));
            System.out.println(file + " " + classes.size() + " classes, changed: " + new TreeSet<>(here));
        }
        if (!rules.isEmpty()) throw new IllegalStateException("not in " + name + ": " + rules.keySet());
    }

    static void write(List<? extends ClassDef> classes, Path out) throws Exception {
        DexPool pool = new DexPool(Opcodes.forDexVersion(39));
        for (ClassDef def : classes) pool.internClass(def);
        pool.writeTo(new FileDataStore(out.toFile()));
    }

    static ClassDef change(ClassDef def, List<Rule> rules) {
        Map<String, Method> methods = new LinkedHashMap<>();
        for (Method method : def.getMethods()) methods.put(key(method), method);
        List<Field> fields = new ArrayList<>();
        def.getFields().forEach(fields::add);
        int access = def.getAccessFlags();
        for (Rule rule : rules) {
            if (rule.kind.equals("open")) {
                if (!rule.place.contains("->")) {
                    access = opened(access);
                } else if (methods.containsKey(rule.place)) {
                    Method method = methods.get(rule.place);
                    if ((method.getAccessFlags() & AccessFlags.PRIVATE.getValue()) != 0 && !MethodUtil.isStatic(method) && !MethodUtil.isConstructor(method)) {
                        throw new IllegalStateException("take it instead: " + rule.place);
                    }
                    methods.put(rule.place, copy(method, method.getName(), opened(method.getAccessFlags()), method.getImplementation()));
                } else {
                    int at = -1;
                    for (int i = 0; i < fields.size(); i++) if (ReferenceUtil.getFieldDescriptor(fields.get(i)).equals(rule.place)) at = i;
                    if (at < 0) throw new IllegalStateException("no " + rule.place);
                    Field field = fields.get(at);
                    fields.set(at, new ImmutableField(field.getDefiningClass(), field.getName(), field.getType(), opened(field.getAccessFlags()),
                            field.getInitialValue(), field.getAnnotations(), field.getHiddenApiRestrictions()));
                }
                continue;
            }
            Method method = methods.get(rule.place);
            if (method == null || method.getImplementation() == null) throw new IllegalStateException("no " + rule.place);
            if (rule.kind.equals("take")) {
                if (MethodUtil.isConstructor(method)) throw new IllegalStateException("a constructor: " + rule.place);
                Method real = copy(method, REAL + method.getName(), realAccess(method), method.getImplementation());
                methods.put(rule.place, copy(method, method.getName(), method.getAccessFlags() & ~AccessFlags.DECLARED_SYNCHRONIZED.getValue(), forward(method, type(rule.hook))));
                methods.put(key(real), real);
            } else {
                methods.put(rule.place, copy(method, method.getName(), method.getAccessFlags(), inside(method, rule)));
            }
        }
        return new ImmutableClassDef(def.getType(), access, def.getSuperclass(), def.getInterfaces(), def.getSourceFile(), def.getAnnotations(), fields, methods.values());
    }

    static int opened(int access) {
        return access & ~(AccessFlags.PRIVATE.getValue() | AccessFlags.PROTECTED.getValue() | AccessFlags.FINAL.getValue()) | AccessFlags.PUBLIC.getValue();
    }

    static int realAccess(Method method) {
        int keep = AccessFlags.STATIC.getValue() | AccessFlags.SYNCHRONIZED.getValue() | AccessFlags.DECLARED_SYNCHRONIZED.getValue() | AccessFlags.VARARGS.getValue();
        return method.getAccessFlags() & keep | AccessFlags.PUBLIC.getValue() | AccessFlags.FINAL.getValue();
    }

    static Method copy(Method method, String name, int access, MethodImplementation code) {
        Set<HiddenApiRestriction> hidden = name.startsWith(REAL) && !method.getHiddenApiRestrictions().isEmpty() ? Set.of(HiddenApiRestriction.BLACKLIST) : method.getHiddenApiRestrictions();
        return new ImmutableMethod(method.getDefiningClass(), name, method.getParameters(), method.getReturnType(), access, method.getAnnotations(), hidden, code);
    }

    static MethodReference hook(String owner, String name, String self, List<? extends CharSequence> parameters, String result) {
        List<String> types = new ArrayList<>();
        if (self != null) types.add(self);
        for (CharSequence type : parameters) types.add(type.toString());
        return new ImmutableMethodReference(owner, name, types, result);
    }

    /** A new body: it only passes everything to the hook. */
    static MethodImplementation forward(Method method, String owner) {
        String result = method.getReturnType();
        int words = MethodUtil.getParameterRegisterCount(method), size = result.equals("V") ? 0 : result.equals("J") || result.equals("D") ? 2 : 1;
        MethodReference hook = hook(owner, method.getName(), MethodUtil.isStatic(method) ? null : method.getDefiningClass(), method.getParameterTypes(), result);
        MutableMethodImplementation code = new MutableMethodImplementation(Math.max(words, size));
        code.addInstruction(words == 0 ? new BuilderInstruction35c(Opcode.INVOKE_STATIC, 0, 0, 0, 0, 0, 0, hook) : new BuilderInstruction3rc(Opcode.INVOKE_STATIC_RANGE, 0, words, hook));
        if (size > 0) code.addInstruction(new BuilderInstruction11x(moveResult(result), 0));
        code.addInstruction(size == 0 ? new BuilderInstruction10x(Opcode.RETURN_VOID) : new BuilderInstruction11x(size == 2 ? Opcode.RETURN_WIDE : isObject(result) ? Opcode.RETURN_OBJECT : Opcode.RETURN, 0));
        return code;
    }

    static boolean isObject(String type) {
        return type.startsWith("L") || type.startsWith("[");
    }

    static Opcode moveResult(String type) {
        return isObject(type) ? Opcode.MOVE_RESULT_OBJECT : type.equals("J") || type.equals("D") ? Opcode.MOVE_RESULT_WIDE : Opcode.MOVE_RESULT;
    }

    /** The changes inside a method. */
    static MethodImplementation inside(Method method, Rule rule) {
        MutableMethodImplementation code = new MutableMethodImplementation(method.getImplementation());
        String owner = rule.hook, name = null;
        if (rule.kind.equals("start") || rule.kind.equals("const")) {
            name = owner.substring(owner.lastIndexOf('.') + 1);
            owner = owner.substring(0, owner.lastIndexOf('.'));
        }
        owner = type(owner);
        if (rule.kind.equals("start")) {
            int words = MethodUtil.getParameterRegisterCount(method);
            MethodReference hook = hook(owner, name, MethodUtil.isStatic(method) ? null : method.getDefiningClass(), method.getParameterTypes(), "V");
            code.addInstruction(0, words == 0 ? new BuilderInstruction35c(Opcode.INVOKE_STATIC, 0, 0, 0, 0, 0, 0, hook)
                    : new BuilderInstruction3rc(Opcode.INVOKE_STATIC_RANGE, code.getRegisterCount() - words, words, hook));
            return code;
        }
        int done = 0;
        for (int i = 0; i < code.getInstructions().size(); i++) {
            Instruction old = code.getInstructions().get(i);
            if (rule.kind.equals("const")) {
                if (!(old instanceof NarrowLiteralInstruction number) || !(old instanceof OneRegisterInstruction to) || old instanceof TwoRegisterInstruction
                        || number.getNarrowLiteral() != Integer.decode(rule.what)) continue;
                ask(code, i++, new BuilderInstruction35c(Opcode.INVOKE_STATIC, 0, 0, 0, 0, 0, 0, hook(owner, name, null, List.of(), "I")), Opcode.MOVE_RESULT, to.getRegisterA());
            } else {
                if (!(old instanceof ReferenceInstruction reference) || !describe(reference.getReference()).equals(rule.what)) continue;
                Opcode opcode = old.getOpcode();
                if (rule.kind.equals("call")) {
                    MethodReference called = (MethodReference) reference.getReference();
                    boolean isStatic = opcode == Opcode.INVOKE_STATIC || opcode == Opcode.INVOKE_STATIC_RANGE;
                    MethodReference hook = hook(owner, called.getName(), isStatic ? null : called.getDefiningClass(), called.getParameterTypes(), called.getReturnType());
                    if (old instanceof RegisterRangeInstruction range) {
                        code.replaceInstruction(i, new BuilderInstruction3rc(Opcode.INVOKE_STATIC_RANGE, range.getStartRegister(), range.getRegisterCount(), hook));
                    } else {
                        FiveRegisterInstruction five = (FiveRegisterInstruction) old;
                        code.replaceInstruction(i, new BuilderInstruction35c(Opcode.INVOKE_STATIC, five.getRegisterCount(), five.getRegisterC(), five.getRegisterD(), five.getRegisterE(), five.getRegisterF(), five.getRegisterG(), hook));
                    }
                } else {
                    if (!opcode.name.startsWith("sget") && !opcode.name.startsWith("iget")) continue;
                    FieldReference field = (FieldReference) reference.getReference();
                    boolean isStatic = opcode.name.startsWith("sget");
                    MethodReference hook = hook(owner, field.getName(), isStatic ? null : field.getDefiningClass(), List.of(), field.getType());
                    int from = isStatic ? 0 : ((TwoRegisterInstruction) old).getRegisterB();
                    ask(code, i++, new BuilderInstruction35c(Opcode.INVOKE_STATIC, isStatic ? 0 : 1, from, 0, 0, 0, 0, hook), moveResult(field.getType()), ((OneRegisterInstruction) old).getRegisterA());
                }
            }
            done++;
        }
        if (done != rule.count) throw new IllegalStateException(done + " instead of " + rule.count + " places for " + rule.what + " in " + rule.place);
        return code;
    }

    static void ask(MutableMethodImplementation code, int at, BuilderInstruction call, Opcode result, int register) {
        code.replaceInstruction(at, call);
        code.addInstruction(at + 1, new BuilderInstruction11x(result, register));
    }

    static String describe(Reference reference) {
        if (reference instanceof MethodReference method) return key(method);
        if (reference instanceof FieldReference field) return ReferenceUtil.getFieldDescriptor(field);
        return "";
    }

    /** Mark everything in a dex file of ours as not for apps, as Android does with its own internal code. */
    static void hide(Path in, Path out) throws Exception {
        Set<HiddenApiRestriction> hidden = Set.of(HiddenApiRestriction.BLACKLIST);
        List<ClassDef> classes = new ArrayList<>();
        for (DexBackedDexFile dex : load(in.toString()).values()) {
            for (ClassDef def : dex.getClasses()) {
                List<Field> fields = new ArrayList<>();
                List<Method> methods = new ArrayList<>();
                for (Field f : def.getFields()) fields.add(new ImmutableField(f.getDefiningClass(), f.getName(), f.getType(), f.getAccessFlags(), f.getInitialValue(), f.getAnnotations(), hidden));
                for (Method m : def.getMethods()) methods.add(new ImmutableMethod(m.getDefiningClass(), m.getName(), m.getParameters(), m.getReturnType(), m.getAccessFlags(), m.getAnnotations(), hidden, m.getImplementation()));
                classes.add(new ImmutableClassDef(def.getType(), def.getAccessFlags(), def.getSuperclass(), def.getInterfaces(), def.getSourceFile(), def.getAnnotations(), fields, methods));
            }
        }
        write(classes, out);
    }

    // Class files for javac

    /** Class files without code, with every member of the image's classes, so that javac checks the hooks against them. */
    static void stubs(Path out, List<Rule> rules, List<String> inputs) throws Exception {
        Set<String> taken = new HashSet<>(), open = new HashSet<>(), done = new HashSet<>();
        for (Rule rule : rules) (rule.kind.equals("take") ? taken : rule.kind.equals("open") ? open : new HashSet<String>()).add(rule.place);
        List<DexBackedDexFile> dexes = new ArrayList<>();
        for (String input : inputs) dexes.addAll(load(input).values());
        for (DexBackedDexFile dex : dexes) {
            for (ClassDef def : dex.getClasses()) {
                if (annotations(def.getAnnotations()).get("InnerClass.accessFlags") instanceof IntEncodedValue flags) NESTED.putIfAbsent(def.getType(), flags.getValue());
            }
        }
        try (ZipOutputStream zip = new ZipOutputStream(new FileOutputStream(out.toFile()))) {
            zip.setLevel(1);
            for (DexBackedDexFile dex : dexes) {
                for (ClassDef def : dex.getClasses()) {
                    if (!done.add(def.getType())) continue;
                    zip.putNextEntry(new ZipEntry(internal(def.getType()) + ".class"));
                    zip.write(stub(def, taken, open));
                }
            }
        }
        System.out.println(done.size() + " classes");
    }

    static String internal(String type) {
        return type.startsWith("L") ? type.substring(1, type.length() - 1) : type;
    }

    static byte[] stub(ClassDef def, Set<String> taken, Set<String> open) {
        ClassWriter writer = new ClassWriter(0);
        int access = def.getAccessFlags();
        if (open.contains(def.getType())) access = opened(access);
        Map<String, EncodedValue> about = annotations(def.getAnnotations());
        boolean isInterface = AccessFlags.INTERFACE.isSet(access);
        writer.visit(61, (isInterface ? 0 : 0x20) | access & 0x7611, internal(def.getType()), signature(about), internal(def.getSuperclass() == null ? "Ljava/lang/Object;" : def.getSuperclass()),
                def.getInterfaces().stream().map(Dex::internal).toArray(String[]::new));
        String outer = null;
        if (about.get("InnerClass.accessFlags") instanceof IntEncodedValue flags) {
            if (about.get("InnerClass.name") instanceof StringEncodedValue name) {
                outer = def.getType().substring(1, def.getType().length() - 2 - name.getValue().length());
                if (def.getType().equals("L" + outer + "$" + name.getValue() + ";")) writer.visitInnerClass(internal(def.getType()), outer, name.getValue(), open.contains(def.getType()) ? opened(flags.getValue()) : flags.getValue());
            }
        }
        if (about.get("MemberClasses.value") instanceof ArrayEncodedValue members) {
            for (EncodedValue value : members.getValue()) {
                String inner = ((TypeEncodedValue) value).getValue();
                String prefix = "L" + internal(def.getType()) + "$";
                if (!inner.startsWith(prefix)) continue;
                int flags = NESTED.getOrDefault(inner, 0x9);
                writer.visitInnerClass(internal(inner), internal(def.getType()), inner.substring(prefix.length(), inner.length() - 1), open.contains(inner) ? opened(flags) : flags);
            }
        }
        for (Field field : def.getFields()) {
            int flags = field.getAccessFlags();
            if (AccessFlags.SYNTHETIC.isSet(flags)) continue;
            if (open.contains(ReferenceUtil.getFieldDescriptor(field))) flags = opened(flags);
            writer.visitField(flags & 0xffff, field.getName(), field.getType(), signature(annotations(field.getAnnotations())), AccessFlags.FINAL.isSet(flags) ? constant(field.getInitialValue()) : null).visitEnd();
        }
        for (Method method : def.getMethods()) {
            String key = key(method);
            int flags = method.getAccessFlags();
            if (open.contains(key)) flags = opened(flags);
            method(writer, method, method.getName(), flags);
            if (taken.contains(key)) method(writer, method, REAL + method.getName(), realAccess(method));
        }
        writer.visitEnd();
        return writer.toByteArray();
    }

    /** The flags of every nested class: its outer class says them too, and javac believes whichever it reads first. */
    static final Map<String, Integer> NESTED = new HashMap<>();

    static void method(ClassWriter writer, Method method, String name, int access) {
        if (name.equals("<clinit>")) return;
        StringBuilder type = new StringBuilder("(");
        for (CharSequence parameter : method.getParameterTypes()) type.append(parameter);
        Map<String, EncodedValue> about = annotations(method.getAnnotations());
        String[] thrown = about.get("Throws.value") instanceof ArrayEncodedValue list ? list.getValue().stream().map(v -> internal(((TypeEncodedValue) v).getValue())).toArray(String[]::new) : null;
        writer.visitMethod(access & 0x15ff & ~0x100 & ~0x20, name, type.append(")").append(method.getReturnType()).toString(), signature(about), thrown).visitEnd();
    }

    static Map<String, EncodedValue> annotations(Set<? extends Annotation> all) {
        Map<String, EncodedValue> out = new HashMap<>();
        for (Annotation annotation : all) {
            if (!annotation.getType().startsWith("Ldalvik/annotation/")) continue;
            String name = annotation.getType().substring(19, annotation.getType().length() - 1);
            for (AnnotationElement element : annotation.getElements()) out.put(name + "." + element.getName(), element.getValue());
        }
        return out;
    }

    static String signature(Map<String, EncodedValue> about) {
        if (!(about.get("Signature.value") instanceof ArrayEncodedValue parts)) return null;
        StringBuilder out = new StringBuilder();
        for (EncodedValue part : parts.getValue()) out.append(((StringEncodedValue) part).getValue());
        return out.toString();
    }

    static Object constant(EncodedValue value) {
        if (value instanceof IntEncodedValue v) return v.getValue();
        if (value instanceof LongEncodedValue v) return v.getValue();
        if (value instanceof FloatEncodedValue v) return v.getValue();
        if (value instanceof DoubleEncodedValue v) return v.getValue();
        if (value instanceof StringEncodedValue v) return v.getValue();
        if (value instanceof BooleanEncodedValue v) return v.getValue() ? 1 : 0;
        if (value instanceof ByteEncodedValue v) return (int) v.getValue();
        if (value instanceof ShortEncodedValue v) return (int) v.getValue();
        if (value instanceof CharEncodedValue v) return (int) v.getValue();
        return null;
    }

    // Checking

    /**
     * Everything that the new classes use has to exist, either in them or in the image. The other way round too:
     * a changed method that calls a hook which is not there would only fail on the phone, in the middle of its start.
     */
    static void check(List<String> added, List<String> image) throws Exception {
        Map<String, ClassDef> known = new HashMap<>();
        List<ClassDef> ours = new ArrayList<>();
        for (String path : added) for (DexBackedDexFile dex : load(path).values()) ours.addAll(dex.getClasses());
        for (ClassDef def : ours) known.putIfAbsent(def.getType(), def);
        List<ClassDef> changed = new ArrayList<>();
        for (String path : image) {
            for (DexBackedDexFile dex : load(path).values()) {
                for (ClassDef def : dex.getClasses()) known.putIfAbsent(def.getType(), def);
                if (dex.getMethodSection().stream().noneMatch(m -> m.getDefiningClass().startsWith(OURS))) continue;
                for (ClassDef def : dex.getClasses()) if (!def.getType().startsWith(OURS)) changed.add(def);
            }
        }
        Set<String> missing = new TreeSet<>();
        int uses = 0, hooks = 0;
        for (ClassDef def : changed) {
            for (Method method : def.getMethods()) {
                if (method.getImplementation() == null) continue;
                for (Instruction instruction : method.getImplementation().getInstructions()) {
                    if (!(instruction instanceof ReferenceInstruction use) || !(use.getReference() instanceof MethodReference called) || !called.getDefiningClass().startsWith(OURS)) continue;
                    hooks++;
                    String problem = problem(def, instruction.getOpcode(), called, known);
                    if (problem != null) missing.add(problem + "  in " + key(method));
                }
            }
        }
        for (ClassDef def : ours) {
            for (Method method : def.getMethods()) {
                if (method.getImplementation() == null) continue;
                for (Instruction instruction : method.getImplementation().getInstructions()) {
                    if (!(instruction instanceof ReferenceInstruction use)) continue;
                    uses++;
                    String problem = problem(def, instruction.getOpcode(), use.getReference(), known);
                    if (problem != null) missing.add(problem + "  in " + key(method));
                }
            }
        }
        System.out.println(ours.size() + " classes use " + uses + " things, the image calls a hook in " + hooks + " places");
        missing.forEach(System.out::println);
        if (!missing.isEmpty()) System.exit(1);
    }

    static String problem(ClassDef from, Opcode opcode, Reference reference, Map<String, ClassDef> known) {
        if (reference instanceof TypeReference type) {
            String name = type.getType().replaceFirst("^\\[+", "");
            if (!name.startsWith("L")) return null;
            return known.containsKey(name) ? null : "no class " + name;
        }
        if (reference instanceof MethodReference method) {
            if (method.getDefiningClass().startsWith("[")) return null;
            Method found = find(method.getDefiningClass(), known, new HashSet<>(), def -> {
                for (Method m : def.getMethods()) if (m.getName().equals(method.getName()) && m.getReturnType().equals(method.getReturnType()) && MethodUtil.getShorty(m.getParameterTypes(), "V").equals(MethodUtil.getShorty(method.getParameterTypes(), "V"))
                        && m.getParameterTypes().stream().map(CharSequence::toString).toList().equals(method.getParameterTypes().stream().map(CharSequence::toString).toList())) return m;
                return null;
            });
            if (found == null) return "no method " + key(method);
            if (MethodUtil.isStatic(found) != opcode.name.startsWith("invoke-static")) return "static or not: " + key(method);
            return allowed(from, found.getDefiningClass(), found.getAccessFlags(), known) ? null : "not allowed to call " + key(found);
        }
        if (reference instanceof FieldReference field) {
            Field found = find(field.getDefiningClass(), known, new HashSet<>(), def -> {
                for (Field f : def.getFields()) if (f.getName().equals(field.getName()) && f.getType().equals(field.getType())) return f;
                return null;
            });
            if (found == null) return "no field " + ReferenceUtil.getFieldDescriptor(field);
            if (AccessFlags.STATIC.isSet(found.getAccessFlags()) != opcode.name.startsWith("s")) return "static or not: " + ReferenceUtil.getFieldDescriptor(field);
            return allowed(from, found.getDefiningClass(), found.getAccessFlags(), known) ? null : "not allowed to use " + ReferenceUtil.getFieldDescriptor(found);
        }
        return null;
    }

    static boolean allowed(ClassDef from, String owner, int access, Map<String, ClassDef> known) {
        if (from.getType().equals(owner)) return true;
        boolean near = from.getType().substring(0, from.getType().lastIndexOf('/') + 1).equals(owner.substring(0, owner.lastIndexOf('/') + 1));
        if (!near && !AccessFlags.PUBLIC.isSet(known.get(owner).getAccessFlags())) return false;
        if (AccessFlags.PUBLIC.isSet(access)) return true;
        if (AccessFlags.PRIVATE.isSet(access)) return false;
        if (near) return true;
        if (!AccessFlags.PROTECTED.isSet(access)) return false;
        for (ClassDef def = from; def != null; def = known.get(def.getSuperclass())) if (def.getType().equals(owner)) return true;
        return false;
    }

    static <T> T find(String type, Map<String, ClassDef> known, Set<String> seen, java.util.function.Function<ClassDef, T> look) {
        ClassDef def = known.get(type);
        if (def == null || !seen.add(type)) return null;
        T found = look.apply(def);
        if (found == null && def.getSuperclass() != null) found = find(def.getSuperclass(), known, seen, look);
        for (String parent : def.getInterfaces()) if (found == null) found = find(parent, known, seen, look);
        return found;
    }

    /** List the classes that differ between two jars. Everything counts: flags, annotations, code and line numbers. */
    static void same(String one, String two) throws Exception {
        Map<String, Integer> first = prints(one), second = prints(two);
        Set<String> names = new TreeSet<>(first.keySet());
        names.addAll(second.keySet());
        int equal = 0;
        for (String name : names) {
            if (first.get(name) == null) System.out.println("new      " + name);
            else if (second.get(name) == null) System.out.println("missing  " + name);
            else if (!first.get(name).equals(second.get(name))) System.out.println("changed  " + name);
            else equal++;
        }
        System.out.println(equal + " equal");
    }

    static Map<String, Integer> prints(String path) throws Exception {
        Map<String, Integer> out = new HashMap<>();
        var options = new com.android.tools.smali.baksmali.BaksmaliOptions();
        for (DexBackedDexFile dex : load(path).values()) {
            dex.getClasses().parallelStream().forEach(def -> {
                var text = new java.io.StringWriter();
                try (var writer = new com.android.tools.smali.baksmali.formatter.BaksmaliWriter(text)) {
                    new com.android.tools.smali.baksmali.Adaptors.ClassDefinition(options, def).writeTo(writer);
                } catch (Exception e) {
                    throw new RuntimeException(e);
                }
                synchronized (out) {
                    out.putIfAbsent(def.getType(), text.toString().hashCode());
                }
            });
        }
        return out;
    }
}
