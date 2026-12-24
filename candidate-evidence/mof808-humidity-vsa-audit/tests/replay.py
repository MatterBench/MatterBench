"""Offline numeric-language runner. Usage: python3 replay.py reducer.py inputs.json params.json
Only data are passed to solve. No imports, arbitrary host calls or code evaluation.
"""
import ast,bisect,json,math,operator,sys
from pathlib import Path

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,
     ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod,ast.Pow:operator.pow,
     ast.USub:operator.neg,ast.UAdd:operator.pos,ast.Not:operator.not_,
     ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge,
     ast.In:lambda x,y:x in y,ast.NotIn:lambda x,y:x not in y,ast.Is:operator.is_,ast.IsNot:operator.is_not}
LIB={f.__name__:f for f in [abs,min,max,sum,round,len,range,int,float,bool,list,tuple,dict,sorted,zip,enumerate,
                            reversed,all,any,math.exp,math.log,math.log10,math.sqrt,math.hypot,math.floor,math.ceil,
                            math.fsum,math.isfinite,math.sin,math.cos,math.atan2,bisect.bisect_left,bisect.bisect_right]}
METHODS={list:{'append':list.append,'extend':list.extend,'pop':list.pop,'sort':list.sort,'reverse':list.reverse,
               'copy':list.copy,'index':list.index,'count':list.count},
         dict:{'get':dict.get,'items':dict.items,'keys':dict.keys,'values':dict.values,'copy':dict.copy,'pop':dict.pop}}
MAX=1000000


def bounded(v):
    if type(v) is int and v.bit_length()>4096:raise ValueError('integer too large')
    if type(v) in (list,dict,str,range,tuple) and len(v)>MAX:raise ValueError('sequence too long')
    return v


def binary(op,a,b):
    if op==ast.Mult:
        for u,v in ((a,b),(b,a)):
            if type(u) in (list,tuple,str) and len(u)*v>MAX:raise ValueError('sequence too long')
    if op==ast.Pow and type(a)==int and abs(b)>2048:raise ValueError('integer exponent too large')
    if op==ast.Mod and isinstance(a,str):raise ValueError('no formatting')
    return bounded(OPS[op](a,b))


class Return(Exception):pass
class Break(Exception):pass
class Continue(Exception):pass


class Numerics:
    def __init__(self,text):
        if len(text.encode('utf8'))>262144:raise ValueError('program exceeds 256 KiB')
        self.funcs={}
        self.constants={}
        self.budget=5000000
        tree=ast.parse(text)
        for n in tree.body:
            if isinstance(n,ast.FunctionDef):
                args=n.args
                if n.decorator_list or args.vararg or args.kwarg or args.kwonlyargs or args.defaults or args.posonlyargs:raise ValueError('simple positional functions')
                self.funcs[n.name]=([a.arg for a in args.args],self.block(n.body))
            elif isinstance(n,(ast.Assign,ast.Expr)):self.stmt(n)(self.constants)
            else:raise ValueError('only functions, constants and expressions at module level')

    def call(self,name,args):
        if name in self.funcs:
            names,body=self.funcs[name]
            if len(names)!=len(args):raise ValueError('argument count')
            env=dict(self.constants)
            env.update(zip(names,args))
            try:body(env)
            except Return as r:return r.args[0]
            return None
        if name in LIB:return bounded(LIB[name](*args))
        raise ValueError('unknown numeric function '+name)

    def tick(self):
        self.budget-=1
        if self.budget<0:raise ValueError('statement budget exceeded')

    def expr(self,n):
        if n is None:return lambda env:None
        if isinstance(n,ast.Constant) and type(n.value) in (int,float,str,bool,type(None)):
            v=bounded(n.value)
            return lambda env:v
        if isinstance(n,ast.Name):return lambda env:env[n.id]
        if isinstance(n,(ast.List,ast.Tuple)):
            es=list(map(self.expr,n.elts))
            if isinstance(n,ast.Tuple):return lambda env:tuple(e(env) for e in es)
            return lambda env:[e(env) for e in es]
        if isinstance(n,ast.Dict):
            kv=[(self.expr(k),self.expr(v)) for k,v in zip(n.keys,n.values)]
            return lambda env:{k(env):v(env) for k,v in kv}
        if isinstance(n,ast.Slice):
            a,b,c=map(self.expr,(n.lower,n.upper,n.step))
            return lambda env:slice(a(env),b(env),c(env))
        if isinstance(n,ast.Subscript):
            val,key=self.expr(n.value),self.expr(n.slice)
            return lambda env:val(env)[key(env)]
        if isinstance(n,ast.BinOp):
            l,r=self.expr(n.left),self.expr(n.right)
            return lambda env:binary(type(n.op),l(env),r(env))
        if isinstance(n,ast.UnaryOp):
            op,x=OPS[type(n.op)],self.expr(n.operand)
            return lambda env:op(x(env))
        if isinstance(n,ast.BoolOp):
            parts=list(map(self.expr,n.values))
            end=isinstance(n.op,ast.Or)
            def logic(env):
                for e in parts:
                    z=e(env)
                    if bool(z)==end:break
                return z
            return logic
        if isinstance(n,ast.Compare):
            l=self.expr(n.left)
            parts=[(OPS[type(k)],self.expr(b)) for k,b in zip(n.ops,n.comparators)]
            def compare(env):
                a=l(env)
                for op,b in parts:
                    z=b(env)
                    if not op(a,z):return False
                    a=z
                return True
            return compare
        if isinstance(n,ast.IfExp):
            test,a,b=map(self.expr,(n.test,n.body,n.orelse))
            return lambda env:a(env) if test(env) else b(env)
        if isinstance(n,ast.Call) and not n.keywords:
            args=list(map(self.expr,n.args))
            if isinstance(n.func,ast.Name):
                return lambda env:self.call(n.func.id,[f(env) for f in args])
            if isinstance(n.func,ast.Attribute):
                obj=self.expr(n.func.value)
                def method(env):
                    y=obj(env)
                    v=METHODS[type(y)][n.func.attr](y,*[f(env) for f in args])
                    bounded(y)
                    return v
                return method
        if isinstance(n,(ast.ListComp,ast.GeneratorExp,ast.DictComp)):
            ismap=isinstance(n,ast.DictComp)
            if ismap:key,val=self.expr(n.key),self.expr(n.value)
            else:val=self.expr(n.elt)
            parts=[(self.target(x.target),self.expr(x.iter),list(map(self.expr,x.ifs))) for x in n.generators]
            def build(env):
                local=env.copy()
                out={} if ismap else []
                def descend(i):
                    store,seq,tests=parts[i]
                    for x in seq(local):
                        self.tick()
                        store(local,x)
                        if all(c(local) for c in tests):
                            if i+1<len(parts):descend(i+1)
                            elif ismap:out[key(local)]=val(local)
                            else:out.append(val(local))
                descend(0)
                return bounded(out)
            return build
        raise ValueError('unsupported expression on line '+str(n.lineno))

    def target(self,n):
        if isinstance(n,ast.Name):return lambda env,x:operator.setitem(env,n.id,x)
        if isinstance(n,(ast.List,ast.Tuple)):
            ts=list(map(self.target,n.elts))
            def unpack(env,x):
                y=list(x)
                if len(y)!=len(ts):raise ValueError('unpack length')
                for t,v in zip(ts,y):t(env,v)
            return unpack
        if isinstance(n,ast.Subscript):
            data,key=self.expr(n.value),self.expr(n.slice)
            def setat(env,x):
                item=data(env)
                operator.setitem(item,key(env),x)
                bounded(item)
            return setat
        raise ValueError('assignment target')

    def block(self,body):
        code=list(map(self.stmt,body))
        def run(env):
            for f in code:
                self.tick()
                f(env)
        return run

    def stmt(self,n):
        if isinstance(n,ast.Assign):
            f=self.expr(n.value)
            stores=list(map(self.target,n.targets))
            def put(env):
                v=f(env)
                for t in stores:t(env,v)
            return put
        if isinstance(n,ast.AugAssign):
            dest,old,f=self.target(n.target),self.expr(n.target),self.expr(n.value)
            return lambda env:dest(env,binary(type(n.op),old(env),f(env)))
        if isinstance(n,ast.If):
            condition,a,b=self.expr(n.test),self.block(n.body),self.block(n.orelse)
            return lambda env:a(env) if condition(env) else b(env)
        if isinstance(n,(ast.For,ast.While)) and not n.orelse:
            body=self.block(n.body)
            if isinstance(n,ast.For):
                store,seq=self.target(n.target),self.expr(n.iter)
                def steps(env):
                    for x in seq(env):
                        store(env,x)
                        yield None
            else:
                condition=self.expr(n.test)
                def steps(env):
                    while condition(env):yield None
            def loop(env):
                for _ in steps(env):
                    try:body(env)
                    except Break:break
                    except Continue:continue
            return loop
        if isinstance(n,ast.Return):
            f=self.expr(n.value)
            def ret(env):raise Return(f(env))
            return ret
        if isinstance(n,ast.Break):
            def stop(env):raise Break()
            return stop
        if isinstance(n,ast.Continue):
            def skip(env):raise Continue()
            return skip
        if isinstance(n,ast.Pass):return lambda env:None
        if isinstance(n,ast.Expr):return self.expr(n.value)
        raise ValueError('unsupported statement on line '+str(n.lineno))


def run(source,case):
    ans=Numerics(source).call('solve',[case])
    data=json.dumps(ans,allow_nan=False,separators=(',',':'))
    if len(data)>1048576:raise ValueError('answer size')
    return data


if __name__=='__main__':
    if len(sys.argv)==1:
        if sys.platform.startswith('linux'):
            import resource
            resource.setrlimit(resource.RLIMIT_AS,(768<<20,768<<20))
            resource.setrlimit(resource.RLIMIT_CPU,(100,100))
        msg=json.load(sys.stdin)
        for case in msg['cases']:print(run(msg['source'],case))
    else:
        source,inputs,params=[Path(x).read_text(encoding='utf-8-sig') for x in sys.argv[1:]]
        print(run(source,{**json.loads(inputs),**json.loads(params)}))
